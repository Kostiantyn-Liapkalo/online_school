from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'active_test': False})
    for model in ('school.student', 'school.teacher'):
        records = env[model].search([])
        env.add_to_compute(records._fields['user_id'], records)
        partners = records.partner_id
        for name in ('student_id', 'teacher_id', 'is_student', 'is_teacher'):
            env.add_to_compute(partners._fields[name], partners)
    env.flush_all()
