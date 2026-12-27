# -*- coding: utf-8 -*-
"""
Inheritance models for extending standard Odoo functionality.
"""

from odoo import models, fields, api


class ResPartner(models.Model):
    """Extend res.partner to add school-related fields."""

    _inherit = 'res.partner'

    school_student_ids = fields.One2many('school.student', 'partner_id')
    school_teacher_ids = fields.One2many('school.teacher', 'partner_id')
    is_student = fields.Boolean(
        compute='_compute_school_roles',
        store=True,
        help='This contact is a school student'
    )
    is_teacher = fields.Boolean(
        compute='_compute_school_roles',
        store=True,
        help='This contact is a school teacher'
    )
    student_id = fields.Many2one(
        'school.student',
        string='Related Student',
        compute='_compute_school_roles',
        store=True,
        help='Related student record'
    )
    teacher_id = fields.Many2one(
        'school.teacher',
        string='Related Teacher',
        compute='_compute_school_roles',
        store=True,
        help='Related teacher record'
    )

    @api.depends('school_student_ids', 'school_teacher_ids')
    def _compute_school_roles(self):
        for partner in self:
            partner.student_id = partner.school_student_ids[:1]
            partner.teacher_id = partner.school_teacher_ids[:1]
            partner.is_student = bool(partner.student_id)
            partner.is_teacher = bool(partner.teacher_id)


class MailActivity(models.Model):
    """Extend mail.activity for school-specific activities."""

    _inherit = 'mail.activity'

    school_course_id = fields.Many2one(
        'school.course',
        string='Related Course',
        help='Course related to this activity'
    )
    school_lesson_id = fields.Many2one(
        'school.lesson',
        string='Related Lesson',
        help='Lesson related to this activity'
    )
