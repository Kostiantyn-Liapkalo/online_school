# Online School

![Odoo Version](https://img.shields.io/badge/Odoo-19.0-blue.svg)
![License](https://img.shields.io/badge/license-LGPL--3-green.svg)

An online school system for Odoo 19: courses, lessons, students, teachers, enrollments, a class schedule, per-class payment tracking, and automatic reminders for students with unpaid classes.

## Contents

1. [Features](#features)
2. [Installing on a server](#installing-on-a-server)
3. [First login and roles](#first-login-and-roles)
4. [Email setup for reminders](#email-setup-for-reminders)
5. [Guide for the administrator-teacher](#guide-for-the-administrator-teacher)
6. [Daily work, step by step](#daily-work-step-by-step)
7. [Payment colors](#payment-colors)
8. [Telegram lesson reminders](#telegram-lesson-reminders)
9. [Unpaid class reminders](#unpaid-class-reminders)
10. [Upgrading the module](#upgrading-the-module)
11. [Known limitations](#known-limitations)
12. [Technical details](#technical-details)
13. [Running the tests](#running-the-tests)

## Features

| Area | What it contains |
|---|---|
| Courses | Name, code, level, dates, teacher, **price per class**, status (Draft / Published / Archived) |
| Lessons | Course learning material: video, text, quiz, assignment; order and status |
| Students and teachers | People records linked to Odoo contacts |
| Enrollments | Student ↔ course, status, progress, grade, PDF certificate |
| Schedule | Calendar of course classes, "held" marking, attendee list |
| Payments | One record per student per class with price and payment; red / green / gray colors |
| Reminders | Email to a student with 5 or more unpaid classes (at most once every 7 days); Telegram reminder before tomorrow's class |
| Telegram | Sends class reminders through the OCA Telegram gateway at 17:00 Europe/Kyiv |

## Installing on a server

The module requires **Odoo 19**, **`web_responsive`** from [OCA/web](https://github.com/OCA/web/tree/19.0/web_responsive), and **`mail_gateway` + `mail_gateway_telegram`** from [OCA/mail](https://github.com/OCA/mail/tree/19.0/mail_gateway). Online School will not install without these dependencies.

### Option A. New server with Docker (recommended)

For a clean Ubuntu 22.04/24.04 server.

1. Install Docker:
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER   # then log out and back in
   ```
2. Create the folders and download the modules:
   ```bash
   mkdir -p ~/odoo/addons && cd ~/odoo
   git clone https://github.com/Kostiantyn-Liapkalo/online_school.git addons/online_school
   git clone --depth 1 -b 19.0 https://github.com/OCA/web.git /tmp/oca_web
   git clone --depth 1 -b 19.0 --filter=blob:none --sparse https://github.com/OCA/mail.git /tmp/oca_mail
   git -C /tmp/oca_mail sparse-checkout set mail_gateway mail_gateway_telegram
   cp -r /tmp/oca_web/web_responsive addons/
   mkdir -p oca && cp -r /tmp/oca_mail/mail_gateway /tmp/oca_mail/mail_gateway_telegram oca/
   ```
3. Create `~/odoo/odoo.conf` with a master password. It protects the database manager (create, delete, back up databases), so choose a separate strong password:
   ```ini
   [options]
   addons_path = /mnt/extra-addons
   data_dir = /var/lib/odoo
   admin_passwd = CHANGE_MASTER_PASSWORD
   ```
4. Create `~/odoo/docker-compose.yml` (replace `CHANGE_PASSWORD` with your database password). Port 8069 is bound to the server itself only, so nobody can reach Odoo from outside before the default `admin` password is changed:
   ```yaml
   services:
     db:
       image: postgres:16
       restart: unless-stopped
       environment:
         POSTGRES_USER: odoo
         POSTGRES_PASSWORD: CHANGE_PASSWORD
         POSTGRES_DB: postgres
       volumes: [db-data:/var/lib/postgresql/data]
     odoo:
       image: odoo:19
       restart: unless-stopped
       depends_on: [db]
       ports: ["127.0.0.1:8069:8069"]
       environment:
         HOST: db
         USER: odoo
         PASSWORD: CHANGE_PASSWORD
       volumes:
         - ./addons:/mnt/extra-addons
         - ./oca:/mnt/oca:ro
         - ./odoo.conf:/etc/odoo/odoo.conf:ro
         - odoo-data:/var/lib/odoo
   volumes:
     db-data:
     odoo-data:
   ```
5. Create the database and install the module (the database is called `school` here):
   ```bash
   docker compose up -d db
   docker compose run --rm odoo odoo -d school -i online_school --without-demo=all --stop-after-init
   docker compose up -d odoo
   ```
   To get sample demo data (courses, students, classes), remove `--without-demo=all`. Demo data is not needed for real use.
6. On your own computer, open an SSH tunnel to the server:
   ```bash
   ssh -L 8069:localhost:8069 user@SERVER_IP
   ```
   and open `http://localhost:8069` in your browser. Login `admin`, password `admin`. **Change the password right away**: avatar in the top right → My Preferences → Account Security → Change Password.
7. Only after that, open access from the internet: put nginx with HTTPS (for example, Let's Encrypt) in front of Odoo, proxying requests to `127.0.0.1:8069`.

### Option B. Odoo 19 is already installed

1. Copy the `online_school` and `web_responsive` folders into any directory listed in `addons_path` in your `odoo.conf`:
   ```bash
   git clone https://github.com/Kostiantyn-Liapkalo/online_school.git /path/to/addons/online_school
   git clone --depth 1 -b 19.0 https://github.com/OCA/web.git /tmp/oca_web
   cp -r /tmp/oca_web/web_responsive /path/to/addons/
   ```
2. Make sure `odoo.conf` sets your own `admin_passwd` (the database manager master password), then restart Odoo.
3. Enable developer mode: Settings → bottom of the page → **Activate the developer mode**.
4. Apps → **Update Apps List** → find "Online School" → **Activate**. `web_responsive` is installed automatically.

## First login and roles

After installation, the main menu shows **Online School**. The `admin` user gets the School Administrator role automatically.

| Role | Can do |
|---|---|
| **School Administrator** | Everything: create and delete courses, students, teachers, classes, payments |
| **School Teacher** | Views and edits courses, students and enrollments; creates and changes classes **of their own courses only**; marks attendance and payment |
| **School Student** | Read-only; sees only their own student record, enrollments and payments |

Roles are inherited: an administrator also has teacher rights, and a teacher also has student rights.

**How to give someone access to Odoo**

1. Settings → Users & Companies → Users → **New**. Enter the name and email (this becomes the login) and save.
2. Enable developer mode. Open Settings → Users & Companies → **Groups**, find the **School Student**, **School Teacher** or **School Administrator** group, click **Add a line** on the Users tab and add the user. Save.
3. Odoo creates a contact for this user. When creating the student or teacher record, select that contact. This links the record to the user (shown in the **User** field), so the teacher sees their own classes and the student sees their own payments. The contact's *Salesperson* has nothing to do with it.

Students and teachers can also be managed without an Odoo login: a record with a contact is enough.

## Email setup for reminders

Without this, reminders are created but **not sent**.

1. Enable developer mode.
2. Settings → Technical → Email → **Outgoing Mail Servers** → New.
3. Enter your mail provider's SMTP settings (for example, Gmail: `smtp.gmail.com`, port 587, TLS, login and app password).
4. Click **Test Connection**, then save.

To check queued emails: Settings → Technical → Email → **Emails**.

## Guide for the administrator-teacher

This section is for a small school where one person runs everything: you are the administrator **and** you teach. The `admin` user already has the School Administrator role, which includes all teacher rights, so you do not need a second login. The detailed screens are described in [Daily work, step by step](#daily-work-step-by-step).

### One-time setup (about 15 minutes)

1. **Change the `admin` password**: avatar in the top right → My Preferences → Account Security.
2. **Set your company details**: Settings → Companies → your company. Set the name, email and **currency**. New courses use the company currency for class prices, and the company email is the sender of payment reminders.
3. **Connect email** so reminders actually leave Odoo: see [Email setup for reminders](#email-setup-for-reminders).
4. **Register yourself as a teacher**: Online School → People → Teachers → New → in *Contact* select the contact of your `admin` user ("Administrator", or "Mitchell Admin" in a database with demo data; rename it to your own name in Contacts first if you like). After saving, the **User** field shows your login.
5. **Create your courses**: Online School → Courses → All Courses → New. Choose yourself as *Main Teacher*, set **Price per Class** and click **Publish**.
6. **Add lessons** (optional, course material): Online School → Courses → Lessons.

### When a new student joins

1. Online School → People → Students → New. Create the contact with an **email**, otherwise the student gets no payment reminders.
2. Online School → Enrollments → Enroll Students: choose the course and the student(s) → **Enroll Students**. Students who are already enrolled in that course are skipped.
3. Open each new enrollment and click **Activate**. Only active students are added to classes.
4. If classes for this course are already scheduled, open each future class and click **Load Enrolled Students**.

### Every week: plan the classes

1. Online School → Schedule → Class Calendar. Use the week view.
2. Click a time slot, enter the topic and the course, then save. The class lasts one hour by default; drag its edge to change it.
3. All active students of the course are added to the class automatically.

### After every class (1 minute)

1. Open the class in the calendar.
2. Switch off **Present** for absent students. Absences are not charged.
3. Click **Mark as Held**. Every present student now owes the class price (red).
4. If someone paid on the spot, click **Paid** on their line (green).

If a class did not take place, click **Cancel** instead: nobody is charged.

### When a student pays

1. Online School → Schedule → Student Payments → list view → filter **Unpaid** → group by **Student**.
2. Click **Paid** on every line the student paid for (or open the student and click the **Unpaid Classes** button).
3. A mistake? Click **Cancel Payment** on that line.

### Every month: check debts

- Student Payments → filter **Unpaid** → group by **Student** shows who owes how much.
- On a student record, **Tuition Debt** is the total amount owed and **Last Payment Reminder** shows when the last reminder email was sent.
- Reminders are automatic: 5 or more unpaid classes, at most once a week. Sent emails are under Settings → Technical → Email → Emails (developer mode).

### When a student finishes or leaves

- Finished the course: open the enrollment → **Complete** → **Issue Certificate**, then Print → **Enrollment Certificate**.
- Left the school: open the enrollment → **Drop**. The student is no longer added to new classes. Their unpaid classes stay unpaid until you mark them paid.
- Taking a break: **Suspend**. Click **Activate** again when they return.

### When you hire another teacher

1. Create an Odoo user for them and add the **School Teacher** group (see [How to give someone access to Odoo](#first-login-and-roles)).
2. Create the teacher record with the contact of that user, then set them as *Main Teacher* of their courses.
3. They can plan and mark classes and payments of **their own courses only**. You still see everything.

## Daily work, step by step

### 1. Teachers

Online School → People → **Teachers** → New. The contact is required (name, email and phone come from it). The teacher number is filled in automatically.

### 2. Course and class price

Online School → Courses → **All Courses** → New.

- Fill in the name, teacher, level and dates.
- Set **Price per Class** to the price of one class. This amount is charged to a student for every held class.
- Click **Publish** when the course is ready.

The price can be changed at any time. A new price applies only to new classes; amounts already charged do not change.

### 3. Lessons (course material)

Online School → Courses → **Lessons** → New. Choose the course, content type and order. A lesson is learning content; a scheduled class is created separately (step 6).

### 4. Students

Online School → People → **Students** → New. The contact is required. **The contact needs an email** for the student to receive reminders.

### 5. Enrolling students in a course

Online School → Enrollments → **Enroll Students**:

1. Choose the course and one or more students → **Enroll Students**.
2. Enrollments are created in **Draft** status. Open each one and click **Activate**.

> Important: only students with an **Active** enrollment are added to classes automatically.

Other enrollment buttons: **Complete** (course finished), **Suspend**, **Drop** (student left), **Issue Certificate**. A course's enrollments are listed on the course record and on the student record.

### 6. Class schedule

Online School → Schedule → **Class Calendar**.

1. Click the day and time in the calendar (or **New**).
2. Enter the name, course, optionally a lesson, start and end.
3. Save. All students with an active enrollment in the course are added to the class automatically.

If a student was enrolled after the class was created, click **Load Enrolled Students** in the class.

The **Classes** button on a course opens its classes in the calendar.

### 7. After a class: attendance and payment

1. Open the class. Untick attendance for students who were absent: absences are not charged.
2. Click **Mark as Held**. For every present student, the class becomes **unpaid (red)**.
3. When a student pays, click **Paid** on their line. The line turns green and the payment date is set automatically.
4. If you made a mistake, **Cancel Payment** sets it back to unpaid.

Other class buttons: **Cancel** (class cancelled, nothing is charged), **Set to Planned** (back to planned).

### 8. Payment overview

Online School → Schedule → **Student Payments** shows every student × class record in a calendar or list. Use the **Unpaid** / **Paid** / **Not Charged Yet** filters and group by student or course.

On the student record:

- the **Unpaid Classes** button shows the number of unpaid classes and opens their list;
- **Tuition Debt** is the total amount owed;
- **Last Payment Reminder** shows when the last reminder was sent.

A paid record cannot be deleted; cancel the payment first.

## Payment colors

| Color | State | When |
|---|---|---|
| Green | Paid | The class is paid |
| Red | Unpaid | The class was held, the student was present and has not paid |
| Gray | Not Charged Yet | The class has not been held yet, was cancelled, or the student was absent |

In the **Class Calendar**, a class is red if at least one present student has not paid for it.

## Telegram lesson reminders

At **17:00 Europe/Kyiv**, Odoo checks for classes scheduled tomorrow. For every active student in a planned class who has a linked Telegram account, it sends one Telegram message with:

- the student's name;
- the lesson date and Kyiv time;
- the course, topic, lesson, and teacher.

The message is sent through the OCA Telegram gateway (`mail_gateway_telegram`), not through a custom Telegram bot client. A student receives the reminder only once for each class.

### Telegram setup

1. Install OCA `mail_gateway` and `mail_gateway_telegram`.
2. Create a Telegram bot with `@BotFather`.
3. In Odoo open **Discuss → Settings → Gateways** and create a Telegram gateway with the bot token.
4. Configure the webhook URL and start the webhook.
5. Ask the student/parent to send `/start` to the bot. Odoo links the Telegram chat to the contact (`res.partner`).
6. Make sure the student's contact has a Telegram gateway channel before the reminder runs.

If several Telegram gateways exist, Online School uses the first Telegram gateway for the current company.

## Unpaid class reminders

- When a student has **5 or more** unpaid classes, Odoo automatically sends them the email "Reminder: you have N unpaid classes" with the number of classes and the amount owed.
- The check runs after every "held" marking or payment change, and daily (scheduled action "Online School: Unpaid Class Reminders").
- A student receives the email **at most once every 7 days**. The date of the last reminder is shown on the student record.
- Students without an email do not receive reminders.

To change the email text: Settings → Technical → Email → **Email Templates** → "Online School: Payment Reminder" (requires developer mode).

## Upgrading the module

When the repository has new changes:

```bash
cd ~/odoo/addons/online_school && git pull
cd ~/odoo
docker compose run --rm odoo odoo -d school -u online_school --stop-after-init
docker compose restart odoo
```

Without Docker: update the module folder, then Apps → Online School → **Upgrade**.

Back up the production database before upgrading: `/web/database/manager` → **Backup** (requires the master password from `odoo.conf`).

## Known limitations

- The **Enrollments** menu only opens the "Enroll Students" wizard; see enrollments on the course and student records.
- The enrollments Kanban view may show the error `Missing 'card' template`; use the list view.
- A certificate can be printed for an enrollment that is not completed; check the status before issuing it.
- Demo data prices do not appear in an already-installed database after a module upgrade; set the course price manually.

## Technical details

- **Odoo**: 19.0
- **Dependencies**: base, mail, contacts, web_responsive (OCA/web), mail_gateway_telegram (OCA/mail)
- **Python dependencies for Telegram**: `python-telegram-bot==22.5`, `lottie==0.7.2`, `cairosvg==2.8.2`
- **Models**: school.course, school.lesson, school.student, school.teacher, school.enrollment, school.session (class), school.attendance (student × class, payment)
- **Scheduled actions**: unpaid class reminders, Telegram lesson reminders at 17:00 Europe/Kyiv
- **License**: LGPL-3

## Running the tests

```bash
docker compose run --rm odoo odoo -d test_school -i online_school \
    --test-enable --test-tags /online_school --stop-after-init --http-port 8070
```

Use a separate, throw-away database (`test_school` above): tests create records and users. Drop it afterwards with `docker compose exec db dropdb -U odoo test_school`.

Author: **Kostiantyn Liapkalo**. Licensed under LGPL-3, see https://www.gnu.org/licenses/lgpl-3.0.en.html
