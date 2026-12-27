# -*- coding: utf-8 -*-
"""Tests for the online_school module."""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user, tagged


class SchoolCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.teacher = cls._create_teacher('Test Teacher')
        cls.course = cls.env['school.course'].create({
            'name': 'Test Course',
            'teacher_id': cls.teacher.id,
            'lesson_price': 100.0,
        })
        cls.student = cls._create_student('Test Student')

    @classmethod
    def _partner(cls, name):
        return cls.env['res.partner'].create({
            'name': name, 'email': f"{name.lower().replace(' ', '.')}@test.com",
        })

    @classmethod
    def _create_teacher(cls, name, **vals):
        return cls.env['school.teacher'].create({'partner_id': cls._partner(name).id, **vals})

    @classmethod
    def _create_student(cls, name, **vals):
        return cls.env['school.student'].create({'partner_id': cls._partner(name).id, **vals})

    def _enroll(self, student, course=None, state='active'):
        return self.env['school.enrollment'].create({
            'student_id': student.id,
            'course_id': (course or self.course).id,
            'state': state,
        })


class TestSchoolCourse(SchoolCase):

    def test_course_creation(self):
        self.assertEqual(self.course.state, 'draft')
        self.assertEqual(self.course.teacher_id, self.teacher)
        self.assertTrue(self.course.code.startswith('COURSE-'))
        self.assertEqual(self.course.currency_id, self.env.company.currency_id)

    def test_default_get_does_not_consume_sequence(self):
        self.assertEqual(self.env['school.course'].default_get(['code'])['code'], 'New')
        other = self.env['school.course'].create({'name': 'Other', 'teacher_id': self.teacher.id})
        self.assertNotEqual(other.code, self.course.code)

    def test_course_states(self):
        self.course.action_publish()
        self.assertEqual(self.course.state, 'published')
        self.course.action_archive()
        self.assertEqual(self.course.state, 'archived')
        self.course.action_draft()
        self.assertEqual(self.course.state, 'draft')

    def test_end_date_before_start_date(self):
        with self.assertRaises(ValidationError):
            self.course.write({'start_date': '2026-02-01', 'end_date': '2026-01-01'})

    def test_counts(self):
        self.env['school.lesson'].create({'name': 'L1', 'course_id': self.course.id})
        self._enroll(self.student)
        self._enroll(self._create_student('Draft Student'), state='draft')
        self.env['school.session'].create({'name': 'S1', 'course_id': self.course.id})
        self.assertEqual(self.course.lesson_count, 1)
        self.assertEqual(self.course.student_count, 1, 'Only active enrollments are counted')
        self.assertEqual(self.course.session_count, 1)
        self.assertEqual(self.teacher.course_count, 1)
        self.assertEqual(self.teacher.total_students, 1)


class TestSchoolPeople(SchoolCase):

    def test_numbers(self):
        self.assertTrue(self.student.student_number.startswith('STU'))
        self.assertTrue(self.teacher.teacher_number.startswith('TCH'))
        self.assertEqual(self.student.status, 'active')
        self.assertEqual(self.teacher.status, 'active')

    def test_partner_fields_are_related(self):
        self.assertEqual(self.student.name, 'Test Student')
        self.assertEqual(self.student.email, 'test.student@test.com')
        self.student.partner_id.name = 'Renamed'
        self.assertEqual(self.student.name, 'Renamed')

    def test_partner_school_roles(self):
        partner = self.student.partner_id
        self.assertTrue(partner.is_student)
        self.assertEqual(partner.student_id, self.student)
        self.assertFalse(partner.is_teacher)
        self.assertEqual(self.teacher.partner_id.teacher_id, self.teacher)

    def test_unique_partner(self):
        with self.assertRaises(ValidationError):
            self.env['school.student'].create({'partner_id': self.student.partner_id.id})
        with self.assertRaises(ValidationError):
            self.env['school.teacher'].create({'partner_id': self.teacher.partner_id.id})

    def test_user_is_the_contact_owner_not_salesperson(self):
        salesperson = new_test_user(self.env, login='sales')
        self.student.partner_id.user_id = salesperson
        self.assertFalse(self.student.user_id)
        user = new_test_user(self.env, login='stud', partner_id=self.student.partner_id.id)
        self.assertEqual(self.student.user_id, user)

    def test_completed_courses(self):
        enrollment = self._enroll(self.student)
        self.assertEqual(self.student.enrollment_count, 1)
        self.assertEqual(self.student.completed_courses, 0)
        enrollment.action_complete()
        self.assertEqual(self.student.completed_courses, 1)


class TestSchoolEnrollment(SchoolCase):

    def setUp(self):
        super().setUp()
        self.enrollment = self._enroll(self.student, state='draft')

    def test_enrollment_creation(self):
        self.assertEqual(self.enrollment.state, 'draft')
        self.assertTrue(self.enrollment.enrollment_number.startswith('ENR-'))
        self.assertEqual(self.enrollment.name, 'Test Student - Test Course')
        self.assertEqual(self.enrollment.teacher_id, self.teacher)

    def test_teacher_follows_course(self):
        other = self._create_teacher('Other Teacher')
        self.course.teacher_id = other
        self.assertEqual(self.enrollment.teacher_id, other)

    def test_workflow(self):
        self.enrollment.action_activate()
        self.assertEqual(self.enrollment.state, 'active')
        self.assertEqual(self.enrollment.start_date, fields.Date.today())
        self.enrollment.action_suspend()
        self.assertEqual(self.enrollment.state, 'suspended')
        self.enrollment.action_complete()
        self.assertEqual(self.enrollment.state, 'completed')
        self.assertEqual(self.enrollment.progress_percentage, 100.0)
        self.assertEqual(self.enrollment.completion_date, fields.Date.today())

    def test_drop(self):
        self.enrollment.action_drop()
        self.assertEqual(self.enrollment.state, 'dropped')

    def test_duplicate_enrollment(self):
        with self.assertRaises(ValidationError):
            self._enroll(self.student)
        self.enrollment.action_drop()
        self.assertTrue(self._enroll(self.student), 'A dropped student can enroll again')

    def test_certificate_only_for_completed(self):
        self.enrollment.action_issue_certificate()
        self.assertFalse(self.enrollment.certificate_issued)
        self.enrollment.action_complete()
        self.enrollment.action_issue_certificate()
        self.assertTrue(self.enrollment.certificate_issued)
        number = self.enrollment.certificate_number
        self.assertTrue(number.startswith('CERT-'))
        self.enrollment.action_issue_certificate()
        self.assertEqual(self.enrollment.certificate_number, number)


class TestSchoolLesson(SchoolCase):

    def setUp(self):
        super().setUp()
        self.lesson = self.env['school.lesson'].create({
            'name': 'Test Lesson',
            'course_id': self.course.id,
        })

    def test_lesson_defaults(self):
        self.assertEqual(self.lesson.state, 'draft')
        self.assertEqual(self.lesson.content_type, 'text')
        self.assertEqual(self.lesson.teacher_id, self.teacher)

    def test_lesson_states(self):
        self.lesson.action_publish()
        self.assertEqual(self.lesson.state, 'published')
        self.lesson.action_archive()
        self.assertEqual(self.lesson.state, 'archived')
        self.lesson.action_draft()
        self.assertEqual(self.lesson.state, 'draft')

    def test_video_url(self):
        self.lesson.video_url = 'not-a-url'
        with self.assertRaises(ValidationError):
            self.lesson.content_type = 'video'
        self.lesson.write({'content_type': 'video', 'video_url': 'https://example.com/v'})

    def test_lessons_deleted_with_course(self):
        self.course.unlink()
        self.assertFalse(self.lesson.exists())


class TestSchoolSession(SchoolCase):

    def test_default_duration_and_dates(self):
        start = fields.Datetime.now()
        session = self.env['school.session'].create({
            'name': 'Class', 'course_id': self.course.id, 'start': start,
        })
        self.assertEqual(session.stop, start + timedelta(hours=1))
        with self.assertRaises(ValidationError):
            session.stop = start - timedelta(hours=1)

    def test_cancelled_class_is_not_charged(self):
        self._enroll(self.student)
        session = self.env['school.session'].create({'name': 'Class', 'course_id': self.course.id})
        session.action_cancel()
        self.assertEqual(session.attendance_ids.payment_state, 'pending')
        self.assertEqual(self.student.debt, 0.0)

    def test_load_enrolled_students(self):
        session = self.env['school.session'].create({'name': 'Class', 'course_id': self.course.id})
        self.assertFalse(session.attendance_ids)
        self._enroll(self.student)
        session.action_load_students()
        session.action_load_students()
        self.assertEqual(session.attendance_ids.student_id, self.student)


class TestSchoolEnrollmentWizard(SchoolCase):

    def test_wizard_enroll_students(self):
        other = self._create_student('Student 2')
        self._enroll(self.student)
        wizard = self.env['school.enrollment.wizard'].create({
            'course_id': self.course.id,
            'student_ids': [(6, 0, [self.student.id, other.id])],
        })
        result = wizard.action_enroll_students()
        created = self.env['school.enrollment'].browse(result['domain'][0][2])
        self.assertEqual(created.student_id, other, 'Already enrolled students are skipped')
        self.assertEqual(created.state, 'draft')
        self.assertEqual(created.teacher_id, self.teacher)

    def test_wizard_nothing_to_enroll(self):
        self._enroll(self.student)
        wizard = self.env['school.enrollment.wizard'].create({
            'course_id': self.course.id,
            'student_ids': [(6, 0, self.student.ids)],
        })
        self.assertEqual(wizard.action_enroll_students(), {'type': 'ir.actions.act_window_close'})


@tagged('post_install', '-at_install')
class TestSchoolAccess(SchoolCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.teacher_user = new_test_user(
            cls.env, login='school_teacher',
            groups='base.group_user,online_school.group_school_teacher',
            partner_id=cls.teacher.partner_id.id,
        )
        cls.student_user = new_test_user(
            cls.env, login='school_student',
            groups='base.group_user,online_school.group_school_student',
            partner_id=cls.student.partner_id.id,
        )
        cls.other_student = cls._create_student('Other Student')
        other_teacher = cls._create_teacher('Other Teacher')
        cls.other_course = cls.env['school.course'].create({
            'name': 'Other Course', 'teacher_id': other_teacher.id,
        })
        for student in (cls.student, cls.other_student):
            for course in (cls.course, cls.other_course):
                cls.env['school.enrollment'].create({
                    'student_id': student.id, 'course_id': course.id, 'state': 'active',
                })
        cls.session = cls.env['school.session'].create({'name': 'Own', 'course_id': cls.course.id})
        cls.other_session = cls.env['school.session'].create({
            'name': 'Foreign', 'course_id': cls.other_course.id,
        })

    def test_teacher_manages_own_classes_only(self):
        Session = self.env['school.session'].with_user(self.teacher_user)
        self.assertEqual(self.session.with_user(self.teacher_user).name, 'Own')
        self.session.with_user(self.teacher_user).action_done()
        self.assertEqual(self.session.state, 'done')
        Session.create({'name': 'New', 'course_id': self.course.id})
        with self.assertRaises(AccessError):
            self.other_session.with_user(self.teacher_user).action_done()
        with self.assertRaises(AccessError):
            Session.create({'name': 'New', 'course_id': self.other_course.id})

    def test_teacher_edits_own_courses_only(self):
        self.course.with_user(self.teacher_user).lesson_price = 50
        with self.assertRaises(AccessError):
            self.other_course.with_user(self.teacher_user).teacher_id = self.teacher

    def test_archived_user_stays_linked(self):
        self.student_user.active = False
        self.assertEqual(self.student.user_id, self.student_user)
        student = self._create_student('Returning Student')
        user = new_test_user(self.env, login='returning', partner_id=student.partner_id.id)
        user.active = False
        self.assertEqual(student.user_id, user)

    def test_teacher_sees_own_course_payments_only(self):
        attendance = self.env['school.attendance'].with_user(self.teacher_user).search([])
        self.assertEqual(attendance.course_id, self.course)
        attendance.action_mark_paid()
        self.assertTrue(all(attendance.mapped('paid')))

    def test_student_sees_own_records_only(self):
        env = self.env(user=self.student_user)
        self.assertEqual(env['school.student'].search([]), self.student)
        self.assertEqual(env['school.enrollment'].search([]).student_id, self.student)
        self.assertEqual(env['school.attendance'].search([]).student_id, self.student)
        with self.assertRaises(AccessError):
            self.other_student.with_user(self.student_user).name
        with self.assertRaises(AccessError):
            self.session.attendance_ids[:1].with_user(self.student_user).paid = True

    def test_admin_has_school_admin_group(self):
        self.assertTrue(self.env.ref('base.user_admin').has_group('online_school.group_school_admin'))
