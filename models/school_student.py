# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import models, fields, api
from odoo.exceptions import ValidationError

from .school_session import REMINDER_INTERVAL_DAYS, REMINDER_THRESHOLD


class SchoolStudent(models.Model):
    """
    Student model for online school.

    Links to res.partner for contact information.
    Tracks student enrollments and progress.
    """
    _name = 'school.student'
    _description = 'School Student'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'partner_id'

    # Student Identification
    student_number = fields.Char(
        required=True,
        copy=False,
        readonly=True,
        default='New'
    )

    # Link to Partner
    user_id = fields.Many2one(
        'res.users',
        string='User',
        compute='_compute_user_id',
        store=True,
        help='Odoo user whose contact is linked to this record'
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Contact',
        required=True,
        ondelete='restrict',
        help='Linked contact record'
    )
    name = fields.Char(
        string='Name',
        related='partner_id.name',
        store=True,
        readonly=True
    )
    email = fields.Char(
        string='Email',
        related='partner_id.email',
        store=True,
        readonly=True
    )
    phone = fields.Char(
        string='Phone',
        related='partner_id.phone',
        store=True,
        readonly=True
    )

    # Academic Information
    registration_date = fields.Date(
        default=fields.Date.today
    )
    status = fields.Selection([
        ('active', 'Active'),
        ('suspended', 'Suspended'),
        ('graduated', 'Graduated'),
        ('inactive', 'Inactive')
    ], string='Student Status', default='active', tracking=True)

    # Relations
    enrollment_ids = fields.One2many(
        'school.enrollment',
        'student_id',
        string='Enrollments'
    )

    # Computed Fields
    enrollment_count = fields.Integer(
        string='Course Enrollments',
        compute='_compute_enrollment_count'
    )
    completed_courses = fields.Integer(
        compute='_compute_completed_courses'
    )

    # Additional Info
    date_of_birth = fields.Date(
        string='Date of Birth'
    )
    notes = fields.Text()

    # Payments
    attendance_ids = fields.One2many(
        'school.attendance',
        'student_id',
        string='Classes'
    )
    currency_id = fields.Many2one(
        'res.currency',
        compute='_compute_currency_id'
    )
    unpaid_lesson_count = fields.Integer(
        string='Unpaid Classes',
        compute='_compute_debt'
    )
    debt = fields.Monetary(
        string='Tuition Debt',
        currency_field='currency_id',
        compute='_compute_debt'
    )
    last_payment_reminder = fields.Datetime(
        string='Last Payment Reminder',
        readonly=True,
        copy=False
    )

    active = fields.Boolean(
        default=True
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('student_number', 'New') == 'New':
                vals['student_number'] = self.env['ir.sequence'].next_by_code('school.student') or 'New'
        return super().create(vals_list)

    # Compute Methods
    @api.depends('partner_id.user_ids.active')
    def _compute_user_id(self):
        for record in self:
            users = record.partner_id.with_context(active_test=False).user_ids
            record.user_id = users.filtered('active')[:1] or users[:1]

    def _compute_currency_id(self):
        for student in self:
            student.currency_id = self.env.company.currency_id

    @api.depends('attendance_ids.payment_state', 'attendance_ids.price')
    def _compute_debt(self):
        """Count held, unpaid classes and their total amount."""
        groups = {
            student.id: (count, amount)
            for student, count, amount in self.env['school.attendance']._read_group(
                [('student_id', 'in', self.ids), ('payment_state', '=', 'unpaid')],
                ['student_id'], ['__count', 'price:sum'])
        }
        for student in self:
            student.unpaid_lesson_count, student.debt = groups.get(student.id, (0, 0.0))

    @api.depends('enrollment_ids')
    def _compute_enrollment_count(self):
        """Count total enrollments."""
        for student in self:
            student.enrollment_count = len(student.enrollment_ids)

    @api.depends('enrollment_ids.state')
    def _compute_completed_courses(self):
        """Count completed courses."""
        for student in self:
            student.completed_courses = len(student.enrollment_ids.filtered(
                lambda e: e.state == 'completed'
            ))

    # Payment Reminders
    def _send_payment_reminders(self):
        """Email students with too many unpaid classes, at most once per interval."""
        template = self.env.ref('online_school.mail_template_payment_reminder', raise_if_not_found=False)
        if not template:
            return
        limit = fields.Datetime.now() - timedelta(days=REMINDER_INTERVAL_DAYS)
        self.invalidate_recordset(['unpaid_lesson_count', 'debt'])
        for student in self.sudo():
            if student.unpaid_lesson_count < REMINDER_THRESHOLD or not student.email:
                continue
            if student.last_payment_reminder and student.last_payment_reminder > limit:
                continue
            template.send_mail(student.id)
            student.last_payment_reminder = fields.Datetime.now()

    @api.model
    def _cron_send_payment_reminders(self):
        self.env['school.attendance'].sudo().search(
            [('payment_state', '=', 'unpaid')]
        ).student_id._send_payment_reminders()

    def action_view_payments(self):
        """Open the payment calendar of the student."""
        action = self.env['ir.actions.act_window']._for_xml_id('online_school.action_school_attendance')
        action['domain'] = [('student_id', '=', self.id)]
        return action

    # Constraints
    @api.constrains('partner_id')
    def _check_unique_partner(self):
        """Ensure one partner can only be one student."""
        for student in self:
            existing = self.search([
                ('partner_id', '=', student.partner_id.id),
                ('id', '!=', student.id)
            ])
            if existing:
                raise ValidationError(
                    self.env._('This contact is already registered as a student.')
                )
