# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSchoolPayment(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        teacher_partner = cls.env['res.partner'].create({'name': 'Teacher'})
        cls.teacher = cls.env['school.teacher'].create({'partner_id': teacher_partner.id})
        cls.course = cls.env['school.course'].create({
            'name': 'Payment Course',
            'teacher_id': cls.teacher.id,
            'lesson_price': 250.0,
        })
        partner = cls.env['res.partner'].create({'name': 'Payer', 'email': 'payer@example.com'})
        cls.student = cls.env['school.student'].create({'partner_id': partner.id})
        cls.env['school.enrollment'].create({
            'student_id': cls.student.id,
            'course_id': cls.course.id,
            'state': 'active',
        })

    def _create_sessions(self, count):
        now = fields.Datetime.now()
        return self.env['school.session'].create([
            {'name': f'Class {i}', 'course_id': self.course.id, 'start': now - timedelta(days=i)}
            for i in range(1, count + 1)
        ])

    def _reminders(self):
        template = self.env.ref('online_school.mail_template_payment_reminder')
        return self.env['mail.mail'].search([
            ('model', '=', 'school.student'),
            ('res_id', '=', self.student.id),
            ('subject', 'ilike', 'unpaid classes'),
        ]).filtered(lambda m: template.subject.split(':')[0] in m.subject)

    def test_payment_states(self):
        session = self._create_sessions(1)
        attendance = session.attendance_ids
        self.assertEqual(attendance.student_id, self.student)
        self.assertEqual(attendance.price, 250.0)
        self.assertEqual(attendance.payment_state, 'pending')
        self.assertEqual(attendance.payment_color, '#adb5bd')

        session.action_done()
        self.assertEqual(attendance.payment_state, 'unpaid')
        self.assertEqual(attendance.payment_color, '#dc3545')
        self.assertEqual(session.payment_state, 'unpaid')
        self.assertEqual(self.student.unpaid_lesson_count, 1)
        self.assertEqual(self.student.debt, 250.0)

        attendance.action_mark_paid()
        self.assertEqual(attendance.payment_state, 'paid')
        self.assertEqual(attendance.payment_color, '#28a745')
        self.assertEqual(attendance.paid_date, fields.Date.context_today(attendance))
        self.assertEqual(self.student.unpaid_lesson_count, 0)

        attendance.action_mark_unpaid()
        self.assertFalse(attendance.paid_date)
        attendance.present = False
        self.assertEqual(attendance.payment_state, 'pending')

    def test_reminder_threshold_and_cooldown(self):
        sessions = self._create_sessions(5)
        sessions[:4].action_done()
        self.assertFalse(self._reminders())
        self.assertFalse(self.student.last_payment_reminder)

        sessions[4].action_done()
        self.assertEqual(self.student.unpaid_lesson_count, 5)
        self.assertEqual(len(self._reminders()), 1)
        self.assertTrue(self.student.last_payment_reminder)

        self._create_sessions(1).action_done()
        self.env['school.student']._cron_send_payment_reminders()
        self.assertEqual(len(self._reminders()), 1, 'No second reminder within 7 days')

        self.student.last_payment_reminder = fields.Datetime.now() - timedelta(days=8)
        self.env['school.student']._cron_send_payment_reminders()
        self.assertEqual(len(self._reminders()), 2)

    def test_roster_and_price(self):
        partner = self.env['res.partner'].create({'name': 'Other', 'email': 'other@example.com'})
        other = self.env['school.student'].create({'partner_id': partner.id})
        self.env['school.enrollment'].create({
            'student_id': other.id, 'course_id': self.course.id, 'state': 'active',
        })
        session = self.env['school.session'].create({
            'name': 'Partial', 'course_id': self.course.id,
            'attendance_ids': [(0, 0, {'student_id': self.student.id})],
        })
        self.assertEqual(session.attendance_ids.student_id, self.student | other)

        self.course.lesson_price = 400.0
        self.assertEqual(session.attendance_ids.mapped('price'), [250.0, 250.0])

        course_2 = self.env['school.course'].create({
            'name': 'Other Course', 'teacher_id': self.teacher.id, 'lesson_price': 500.0,
        })
        self.env['school.enrollment'].create({
            'student_id': other.id, 'course_id': course_2.id, 'state': 'active',
        })
        session.attendance_ids.filtered(lambda a: a.student_id == other).present = False
        session.course_id = course_2
        self.assertEqual(session.attendance_ids.student_id, other)
        self.assertFalse(session.attendance_ids.present, 'Absence kept for students in both courses')
        self.assertEqual(session.attendance_ids.price, 500.0)

    def test_paid_record_cannot_be_deleted(self):
        attendance = self._create_sessions(1).attendance_ids
        attendance.action_mark_paid()
        with self.assertRaises(UserError):
            attendance.unlink()
        attendance.action_mark_unpaid()
        attendance.unlink()
