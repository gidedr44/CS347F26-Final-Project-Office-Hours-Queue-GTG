# Final Project Plan

## Sketch

Your **design sketch** must...

> **NOTE:** The design sketch is located in the [sketch](./sketch) folder.

* **NOT DEPICT USER REGISTRATION, SIGN IN, NOR SIGNOUT**
* depict the main "screens" for an unauthenticated user (e.g. landing page, else?)
  * include possible url for each of these screens
* depict the main "screens" for an authenticated user
  * include possible url for each of these screens
* depict user interface elements necessary to perform CRUD operations.
* depict a navigation menu that will be present on all pages.

## Narrative

Your **project narrative** must begin with the project title, your team name, and the student names and include the following sections (about 200 words each):

* Purpose
  * Clearly state the main idea and intended purpose of your application.
  * Explain a problem your application aims to solve and why it is important.
* Users
  * Identify the primary users of your application, including their background or needs.
  * Justify how your application will benefit these users and improve their experience.
* Features
  * Outline the core functionalities of your application and explain how they will work.
  * Provide a concrete example demonstrating how the application fulfills its purpose.
* Data
  * Describe the types of data that users will create, read, update, and delete (CRUD).
  * Include an example of this data using either real or representative sample values.
  * Include objects and their properties with some notion of those properties types
  * Include your intended relationships between your objects.

---

### "How We Intend to Make the Office Hours Experience Better"

**Team Name:** GTG\
**Team Members:** Philip, Kevin, Nolan, Gideon

### Purpose

The purpose of our application is to make it easier for professors to hold office hours, and for students to attend them. As it stands now, each professor can hold office hours whenever and however they please. This may work for the professor, but it makes it hard on the students who must keep track of where and when the office hours are for every professor they have. Furthermore, professors may advertise or display their office hours differently, and with varying levels of detail on how they are conducted. This makes it difficult for students to find information about each one and know what to expect before attending. While this problem may seem trivial, it stands as an unnecessary obstacle for students to attend office hours. Especially when you consider that, in the modern day, students are already less likely to attend, due to tools like generative AI guiding them through solutions or even solving the problems for them. Our application aims to give students easy access to all of their professor’s office hours, while still giving professors the freedom to customize their own office hours as they please. Students can easily look up and reserve a spot in a professor's office hours. Professors can customize and provide information on how they want their office hours to work. This eliminates any headaches from either party, as all the information and services for students are in one place and the professor can simply reference the app when telling students where to find their office hours. Furthermore, the app can promote student-professor interactions, encouraging students to come to office hours and ask questions as opposed to turning to unverified tools/sources that may provide incorrect information.

### Users

The application serves two primary users: professors and students. Each interacts with office hours from a different side, so the app gives each group its own tools while keeping all information in one shared place.

**Professors** need to manage both their office hours configuration and their office hours schedule. The configuration defines how their office hours work: whether students reserve time slots or join a first-come, first-served queue, where sessions take place (in person, online, or both), how long each slot lasts, and a description of what students should expect and prepare. This preserves each professor’s freedom to run office hours their own way while presenting the information consistently. The schedule has two parts. The future schedule lets professors set recurring weekly hours, add one-time sessions, and cancel or reschedule sessions, with affected students notified automatically. The live queue lets professors see who is waiting and why, call the next student, and mark students as helped or absent.

**Students** need to be able to search for professors and their office hours, and to view the sessions they have reserved. Searching/filtering by professor name or course shows each professor’s times, location, and format, and lets students reserve a slot or join a queue. A personal view lists their upcoming reservations, shows their position in any live queue, and allows them to cancel if plans change.

### Features

#### Student

The core features for the student are to create an account and schedule/view information on a professor's office hours (OH) of their choosing. Students can create an account using their provided JMU email and provide information via a profile section that can be seen by the professors. Students will also have the opportunity to link their account with Canvas so their data, classes, etc. can be populated seamlessly from there.

Once logged in, a student can search for a professor and view their profile as well as their calendar, which will have their scheduled office hours listed. Clicking on an available time slot or “block” will bring up the information on that block. For example, if a professor has office hours from 10-11 am on Monday, 10/26, that time period is considered a “block” of office hours. Clicking on that block will show you where the OH are taking place, what class (if applicable), how many people have signed up and for what “sub-block” of time (if applicable), and general guidelines for what the professor expects and how they personally like to conduct their office hours. For example some professors may only want to go over test questions, or homework assignments, while others are fine with working through a problem together.

When a student finds a block that works for them they can reserve a spot if there is one available. They will have a few fields to fill out including a brief title on what they want to discuss and a longer description of what exactly they are having trouble with. There will also be a few optional fields like a private or public option, where a student can request to have a private “closed door” meeting with a professor if they want to discuss something personal. Upon locking in their spot they will receive an email or text confirming their spot in the block and they will receive reminders at their convenience. They can view the OH they signed up for at any time and can see how many students are ahead of them in the queue (if allowed by the prof.).

#### Professor

The core features for the professor are to create an account and input/create an office hours schedule that is to their liking and will be automatically displayed to the student body. The professor will be able to create an account and input basic information into a profile similar to the student. They can link their Canvas account if they so choose.

Once logged in the professor can create or edit their schedule. They can view a calendar for the current week and create “blocks” of time that they want their office hours to be and on what day of the week. They can make a weekly schedule, i.e. same schedule every week, but they can still add/delete office hours from each day/week as necessary. There will also be integration with some other calendar apps so that a professor can add their office hours to their personal calendar seamlessly.

When creating an office hour “block” the professor has many options. They can choose the date and time, how long or short the block is (in minutes), whether they want students to pick a “sub-block” of time in that block, i.e. reserve a 15min sub-block of time out of the 1 hour long block of OH, or if they want a simple queue, etc. Professors can decide whether anyone can come to their office hours or if only certain classes/sections of students can sign up for a particular block. There is also no time limit to when they can edit their office hours so if they have to make a change last minute, they can do so and the app will automatically notify all of the relevant parties. Professors will be able to view who signed up to their office hours, for what block, and the details of why they reserved their spot. They will also be able to modify the status of a student signed up to a block. For example, if a student only had a quick question and has already left, then the professor can mark the student as “done” in the app and notify the next person in line that they can show up early.

### Data

Our project will store the data related to students, professors, courses, office hour schedules, calendar blocks, and student queues. Users will be able to create, read, update, and delete data depending on if they are a student or part of the faculty. User Accounts will be able to store information about students and professors using the application. Users will be able to create an account, view their profile, update their information, and delete their account.

#### User Account

| Property | Type | Description |
| --- | --- | --- |
| `user_id` | Integer | Unique identifier for the user |
| `name` | String | User’s first and last name |
| `email` | String | User’s email address |
| `role` | String | Student or professor |
| `university_id` | String | User’s identification number |
| `department_id` | Integer | Department the user belongs to |
| `major` | String | Student's major |
| `minor` | String | Student’s minor (if they have one) |
| `class_year` | Integer | Student’s expected graduation year |
| `canvas_account` | String | User’s Canvas account information |

Example:

```json
{
  "user_id": 101,
  "name": "John Smith",
  "email": "john.smith@university.edu",
  "role": "Student",
  "university_id": "S123456",
  "department_id": 1,
  "major": "Computer Science",
  "minor": "Mathematics",
  "class_year": 2027,
  "canvas_account": "johnsmith"
}
```

Students and professors will be able to read and update their account information.

#### Department

The Department object will store information about the academic departments associated with professors and courses.

| Property | Type | Description |
| --- | --- | --- |
| `department_id` | Integer | Unique identifier for the department |
| `department_name` | String | Name of the department |

Example:

```json
{
  "department_id": 1,
  "department_name": "Computer Science"
}
```

Professors and students will be associated with a department through their user accounts; departments will also be associated with courses.

#### Course

The Course object will store information about classes offered by professors. Professors will be able to create, view, update, and delete courses associated with their accounts.

| Property | Type | Description |
| --- | --- | --- |
| `course_id` | Integer | Unique identifier for the course |
| `course_name` | String | Name of the course |
| `course_number` | String | Course department and number |
| `section` | String | Course section |
| `professor_id` | String | Professor teaching the course |
| `department_id` | String | Department offering the course |

Example:

```json
{
  "course_id": 201,
  "course_name": "Data Structures and Algorithms",
  "course_number": "CS 240",
  "section": "001",
  "professor_id": 501,
  "department_id": 1
}
```

A professor may teach multiple courses, and each course will be associated with a professor.

#### Office Hour Schedule

The Office Hour Schedule object will store the office hours created by professors. Professors will be able to create schedules, view saved schedules, update existing schedules, and delete schedules. Professors will be able to import calendar information from external services such as Google Calendar.

| Property | Type | Description |
| --- | --- | --- |
| `schedule_id` | Integer | Unique identifier for the schedule |
| `professor_id` | Integer | Professor who owns the schedule |
| `schedule_name` | String | Name of the schedule |
| `start_date` | Date | First date the schedule applies to |
| `end_date` | Date | Last date the schedule applies to |
| `calendar_source` | String | Source of imported calendar information |
| `created_at` | DateTime | Date and time the schedule was created |

Example:

```json
{
  "schedule_id": 301,
  "professor_id": 501,
  "schedule_name": "Fall 2026 Office Hours",
  "start_date": "2026-08-24",
  "end_date": "2026-12-15",
  "calendar_source": "Google Calendar",
  "created_at": "2026-10-27T10:00:00"
}
```

A professor may have several saved schedules, but each schedule will belong to a single professor.

#### Calendar Block

The Calendar Block object will represent individual blocks of time on a professor’s calendar. Blocks will identify whether a professor is available for office hours, reaching a class, or unavailable.

| Property | Type | Description |
| --- | --- | --- |
| `block_id` | Integer | Unique identifier for the calendar block |
| `schedule_id` | Integer | Schedule the block belongs to |
| `course_id` | Integer, Nullable | Associated course, if applicable |
| `block_date` | Date | Date of the calendar block |
| `start_time` | Time | Starting time |
| `end_time` | Time | Ending time |
| `block_type` | String | Office Hours, Class, or Unavailable |
| `description` | String | Additional information about the block |

Example:

```json
{
  "block_id": 401,
  "schedule_id": 301,
  "course_id": 201,
  "block_date": "2026-10-28",
  "start_time": "10:00",
  "end_time": "11:00",
  "block_type": "Office Hours",
  "description": "CS 240 Office Hours"
}
```

Calendar blocks will be displayed in the professor’s calendar view. Students will be able to read available office hour blocks, but they will not be able to modify the professor’s calendar.

#### Office Hour Queue

The Office Hour Queue object will store students waiting to meet with a professor during office hours. Students will be able to join a queue, view their queue status, and leave the queue. Professors will be able to view the queue, update a student’s status, and remove the student from the queue when their meeting is complete or if they did not show up.

| Property | Type | Description |
| --- | --- | --- |
| `queue_id` | Integer | Unique identifier for the queue entry |
| `block_id` | Integer | Office hour block associated with the queue |
| `student_id` | Integer | Student waiting for office hours |
| `question` | String | Optional description of the student's question |
| `queue_position` | Integer | Student's position in the queue |
| `status` | String | Waiting, In Progress, Completed, or Cancelled |
| `joined_at` | DateTime | Date and time the student joined the queue |

Example:

```json
{
  "queue_id": 601,
  "block_id": 401,
  "student_id": 101,
  "question": "Question about binary search trees",
  "queue_position": 1,
  "status": "Waiting",
  "joined_at": "2026-10-28T10:15:00"
}
```

Students will be able to view their own queue entries and update or delete them by leaving the queue. Professors will be able to view and update queue entries for their office hours.

#### Relationships Between Objects

The application will use the following relationships between its data objects:

* **User and Department:** A department can have multiple users, including students and professors. Each user belongs to one department.
* **Professor and Course:** A professor can teach multiple courses. Each course is associated with one professor.
* **Department and Course:** A department can offer multiple courses. Each course belongs to one department.
* **Professor and Office Hour Schedule:** A professor can create multiple office hour schedules. Each schedule belongs to one professor.
* **Office Hour Schedule and Calendar Block:** A schedule can contain multiple calendar blocks. Each calendar block belongs to one schedule.
* **Course and Calendar Block:** A course can be associated with multiple calendar blocks, while a calendar block can optionally be associated with a course.
* **Calendar Block and Office Hour Queue:** An office hour block can have multiple students in its queue. Each queue entry belongs to one office hour block.
* **Student and Office Hour Queue:** A student can join multiple office hour queues. Each queue entry is associated with one student.

These relationships allow the application to display professors, courses, schedules, calendar blocks, and student queues without storing duplicate information.

## Claims

Draft your expectation of which [claims](./claims.md) you will make for your project.

References are optional, but you may include "Works Cited" if that simplifies the explanation.

> **NOTE:** Do this in the [Google Doc](https://docs.google.com/document/d/1YMpMzVhi1XkRBgWJaXpAU0GvltiSLauAduuuovv3Hs0/edit?tab=t.0). It will be easier to keep track of who did what there.
