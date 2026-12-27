# -*- coding: utf-8 -*-
"""
Wizard for enrolling multiple students to a course.
"""

from odoo import models, fields


class SchoolEnrollmentWizard(models.TransientModel):
    """Wizard for enrolling multiple students to a course."""

    _name = 'school.enrollment.wizard'
    _description = 'Enroll Students Wizard'

    course_id = fields.Many2one(
        'school.course',
        string='Course',
        required=True,
        help='The course to enroll students in'
    )
    student_ids = fields.Many2many(
        'school.student',
        string='Students',
        required=True,
        help='Students to enroll in the course'
    )
    enrollment_date = fields.Date(
        default=fields.Date.today,
        required=True,
        help='Date of enrollment'
    )
    notes = fields.Text(
        help='Additional notes for the enrollment'
    )

    def action_enroll_students(self):
        """Create enrollments for selected students.

        Returns:
            dict: Action to display created enrollments
        """
        self.ensure_one()
        already_enrolled = self.course_id.enrollment_ids.filtered(
            lambda e: e.state not in ('dropped', 'completed')
        ).student_id
        enrollments = self.env['school.enrollment'].create([{
            'student_id': student.id,
            'course_id': self.course_id.id,
            'enrollment_date': self.enrollment_date,
            'notes': self.notes,
            'state': 'draft',
        } for student in self.student_ids - already_enrolled])

        if enrollments:
            return {
                'name': 'Enrollments',
                'type': 'ir.actions.act_window',
                'res_model': 'school.enrollment',
                'view_mode': 'list,form',
                'domain': [('id', 'in', enrollments.ids)],
                'target': 'current',
            }
        return {'type': 'ir.actions.act_window_close'}
