# -*- coding: utf-8 -*-
import html
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

PAYMENT_STATES = [
    ('paid', 'Paid'),
    ('unpaid', 'Unpaid'),
    ('pending', 'Not Charged Yet'),
]
PAYMENT_COLORS = {
    'paid': '#28a745',
    'unpaid': '#dc3545',
    'pending': '#adb5bd',
}
REMINDER_THRESHOLD = 5
REMINDER_INTERVAL_DAYS = 7
LESSON_REMINDER_TIMEZONE = 'Europe/Kyiv'


class SchoolSession(models.Model):
    """
    Scheduled class of a course.

    Holds one attendance line per student; a held class charges
    every present student the course lesson price.
    """
    _name = 'school.session'
    _description = 'Class Session'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start desc'

    name = fields.Char(
        string='Topic',
        required=True,
        tracking=True
    )
    course_id = fields.Many2one(
        'school.course',
        string='Course',
        required=True,
        ondelete='cascade',
        tracking=True
    )
    lesson_id = fields.Many2one(
        'school.lesson',
        string='Lesson',
        domain="[('course_id', '=', course_id)]"
    )
    teacher_id = fields.Many2one(
        'school.teacher',
        string='Teacher',
        related='course_id.teacher_id',
        store=True,
        readonly=True
    )
    start = fields.Datetime(
        required=True,
        default=fields.Datetime.now,
        tracking=True
    )
    stop = fields.Datetime(
        required=True,
        compute='_compute_stop',
        store=True,
        readonly=False,
        precompute=True
    )
    state = fields.Selection([
        ('planned', 'Planned'),
        ('done', 'Held'),
        ('cancelled', 'Cancelled')
    ], string='Status', default='planned', required=True, tracking=True)
    attendance_ids = fields.One2many(
        'school.attendance',
        'session_id',
        string='Attendance'
    )
    payment_state = fields.Selection(
        PAYMENT_STATES,
        string='Payment',
        compute='_compute_payment_state'
    )
    payment_color = fields.Char(
        compute='_compute_payment_state'
    )
    lesson_reminder_sent_ids = fields.Many2many(
        'school.student',
        'school_session_lesson_reminder_rel',
        'session_id',
        'student_id',
        string='Telegram Reminders Sent To',
        copy=False,
        readonly=True
    )

    @api.depends('start')
    def _compute_stop(self):
        for session in self:
            if session.start:
                session.stop = session.start + timedelta(hours=1)

    @api.depends('attendance_ids.payment_state')
    def _compute_payment_state(self):
        for session in self:
            states = set(session.attendance_ids.mapped('payment_state'))
            if 'unpaid' in states:
                session.payment_state = 'unpaid'
            elif 'paid' in states:
                session.payment_state = 'paid'
            else:
                session.payment_state = 'pending'
            session.payment_color = PAYMENT_COLORS[session.payment_state]

    @api.constrains('start', 'stop')
    def _check_dates(self):
        for session in self:
            if session.stop < session.start:
                raise ValidationError(self.env._('Class end must be after its start.'))

    @api.model_create_multi
    def create(self, vals_list):
        sessions = super().create(vals_list)
        sessions.action_load_students()
        return sessions

    def write(self, vals):
        res = super().write(vals)
        if 'course_id' in vals:
            for session in self:
                enrolled = session.course_id.enrollment_ids.filtered(
                    lambda e: e.state == 'active'
                ).student_id
                unpaid = session.attendance_ids.filtered(lambda a: not a.paid)
                unpaid.filtered(lambda a: a.student_id not in enrolled).unlink()
                (unpaid & session.attendance_ids).price = session.course_id.lesson_price
            self.action_load_students()
        if 'state' in vals:
            self.attendance_ids.student_id._send_payment_reminders()
        return res

    def action_load_students(self):
        """Add an attendance line for every active enrollment of the course."""
        for session in self:
            enrolled = session.course_id.enrollment_ids.filtered(
                lambda e: e.state == 'active'
            ).student_id
            missing = enrolled - session.attendance_ids.student_id
            self.env['school.attendance'].create([
                {'session_id': session.id, 'student_id': student.id}
                for student in missing
            ])

    def action_done(self):
        self.write({'state': 'done'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_plan(self):
        self.write({'state': 'planned'})

    @api.model
    def _cron_send_lesson_reminders(self):
        """Send Telegram reminders at 17:00 Europe/Kyiv for tomorrow's classes."""
        try:
            zone = ZoneInfo(LESSON_REMINDER_TIMEZONE)
        except Exception:
            zone = ZoneInfo('UTC')
            _logger.exception('Unable to load timezone %s; using UTC', LESSON_REMINDER_TIMEZONE)
        now_local = fields.Datetime.now().replace(tzinfo=ZoneInfo('UTC')).astimezone(zone)
        if (now_local.hour, now_local.minute) != (17, 0):
            return
        tomorrow_local = now_local + timedelta(days=1)
        tomorrow_start = tomorrow_local.replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow_stop = tomorrow_start + timedelta(days=1)
        domain = [
            ('state', '=', 'planned'),
            ('start', '>=', tomorrow_start.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)),
            ('start', '<', tomorrow_stop.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)),
        ]
        sessions = self.sudo().search(domain)
        if not sessions:
            return
        sessions._send_lesson_reminders()

    def _send_lesson_reminders(self):
        """Send one Telegram reminder to each connected student."""
        gateway = self.env['mail.gateway'].sudo().search([
            ('gateway_type', '=', 'telegram'),
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        if not gateway:
            return
        zone = ZoneInfo(LESSON_REMINDER_TIMEZONE)
        for session in self:
            students = session.attendance_ids.student_id.filtered(
                lambda student: student.status == 'active' and student.active
            )
            students -= session.lesson_reminder_sent_ids
            for student in students:
                channels = student.partner_id.sudo().gateway_channel_ids.filtered(
                    lambda channel: channel.gateway_id == gateway
                )
                if not channels:
                    continue
                body = self._get_lesson_reminder_body(student)
                try:
                    student.partner_id.message_post(
                        body=body,
                        message_type='comment',
                        subtype_xmlid='mail.mt_note',
                        gateway_notifications=[{
                            'partner_id': student.partner_id.id,
                            'channel_type': 'gateway',
                            'gateway_channel_id': channels[:1].id,
                        }],
                    )
                    session.lesson_reminder_sent_ids = [(4, student.id)]
                except Exception:
                    _logger.exception(
                        'Unable to send Telegram lesson reminder for session %s, student %s',
                        session.id,
                        student.id,
                    )

    def _get_lesson_reminder_body(self, student):
        """Build the student-specific reminder shown in Telegram."""
        session = self.sudo()
        local_start = session.start.replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo(LESSON_REMINDER_TIMEZONE))
        date_text = local_start.strftime('%d.%m.%Y')
        time_text = local_start.strftime('%H:%M')
        lines = [
            '<p><strong>Lesson reminder</strong></p>',
            f'<p>Hello <strong>{html.escape(student.name or "")}</strong>, you are expected at the lesson tomorrow.</p>',
            '<ul>',
            f'<li><strong>Date:</strong> {date_text}</li>',
            f'<li><strong>Time:</strong> {time_text} (Kyiv time)</li>',
            f'<li><strong>Course:</strong> {html.escape(session.course_id.name or "")}</li>',
            f'<li><strong>Topic:</strong> {html.escape(session.name or "")}</li>',
        ]
        if session.lesson_id:
            lines.append(f'<li><strong>Lesson:</strong> {html.escape(session.lesson_id.name or "")}</li>')
        if session.teacher_id.partner_id.name:
            lines.append(f'<li><strong>Teacher:</strong> {html.escape(session.teacher_id.partner_id.name)}</li>')
        lines.append('</ul>')
        return ''.join(lines)


class SchoolAttendance(models.Model):
    """
    Attendance and payment of one student for one class session.

    Unpaid (red) once the class is held and the student was present,
    paid (green) once marked as paid, otherwise not charged yet (grey).
    """
    _name = 'school.attendance'
    _description = 'Class Attendance and Payment'
    _order = 'start desc, id'

    session_id = fields.Many2one(
        'school.session',
        string='Class',
        required=True,
        ondelete='cascade'
    )
    student_id = fields.Many2one(
        'school.student',
        string='Student',
        required=True,
        ondelete='cascade'
    )
    course_id = fields.Many2one(
        related='session_id.course_id',
        store=True
    )
    start = fields.Datetime(
        related='session_id.start',
        store=True
    )
    stop = fields.Datetime(
        related='session_id.stop',
        store=True
    )
    present = fields.Boolean(
        default=True
    )
    currency_id = fields.Many2one(
        related='course_id.currency_id'
    )
    price = fields.Monetary(
        string='Amount',
        currency_field='currency_id',
        compute='_compute_price',
        store=True,
        readonly=False
    )
    paid = fields.Boolean()
    paid_date = fields.Date(
        string='Payment Date'
    )
    payment_state = fields.Selection(
        PAYMENT_STATES,
        string='Payment',
        compute='_compute_payment_state',
        store=True
    )
    payment_color = fields.Char(
        compute='_compute_payment_color'
    )

    _unique_student_session = models.Constraint(
        'UNIQUE(session_id, student_id)',
        'A student can only be listed once per class.',
    )

    @api.depends('session_id')
    def _compute_price(self):
        for attendance in self:
            if not (attendance.paid and attendance.price):
                attendance.price = attendance.session_id.course_id.lesson_price

    @api.depends('paid', 'present', 'session_id.state')
    def _compute_payment_state(self):
        for attendance in self:
            if attendance.paid:
                attendance.payment_state = 'paid'
            elif attendance.present and attendance.session_id.state == 'done':
                attendance.payment_state = 'unpaid'
            else:
                attendance.payment_state = 'pending'

    @api.depends('payment_state')
    def _compute_payment_color(self):
        for attendance in self:
            attendance.payment_color = PAYMENT_COLORS[attendance.payment_state or 'pending']

    @api.depends('student_id', 'session_id')
    def _compute_display_name(self):
        for attendance in self:
            attendance.display_name = (
                f'{attendance.student_id.name} - {attendance.course_id.name}: '
                f'{attendance.session_id.name}'
            )

    @api.model_create_multi
    def create(self, vals_list):
        attendances = super().create(vals_list)
        attendances.student_id._send_payment_reminders()
        return attendances

    def write(self, vals):
        if vals.get('paid') and 'paid_date' not in vals:
            vals['paid_date'] = fields.Date.context_today(self)
        elif 'paid' in vals and not vals['paid']:
            vals['paid_date'] = False
        res = super().write(vals)
        if {'present', 'paid'} & set(vals):
            self.student_id._send_payment_reminders()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_paid(self):
        if any(self.mapped('paid')):
            raise UserError(self.env._('Paid class records cannot be deleted. Cancel the payment first.'))

    def action_mark_paid(self):
        self.write({'paid': True})

    def action_mark_unpaid(self):
        self.write({'paid': False})
