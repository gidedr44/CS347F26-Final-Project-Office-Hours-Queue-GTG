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

Our project will store the data related to students, professors, courses, schedules and their weekly sessions, office hours, and student queues. Users will be able to create, read, update, and delete data depending on if they are a student or part of the faculty. User Accounts will be able to store information about students and professors using the application. Users will be able to create an account, view their profile, update their information, and delete their account.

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

#### Schedule

The Schedule object stores a date range, such as a semester, during which a set of weekly sessions repeats. Professors will be able to create, view, update, and delete their schedules, and can reuse one schedule for several sets of office hours.

| Property | Type | Description |
| --- | --- | --- |
| `schedule_id` | Integer | Unique identifier for the schedule |
| `professor_id` | Integer | Professor who owns the schedule |
| `name` | String | Name of the schedule |
| `start_date` | Date | First date the schedule applies to |
| `end_date` | Date | Last date the schedule applies to |

Example:

```json
{
  "schedule_id": 301,
  "professor_id": 501,
  "name": "Fall 2026",
  "start_date": "2026-08-24",
  "end_date": "2026-12-15"
}
```

#### Schedule Session

A Schedule Session is one time slot that repeats every week of its schedule, such as Mondays from 10:00 to 11:00. Sessions are created and edited together with their schedule.

| Property | Type | Description |
| --- | --- | --- |
| `session_id` | Integer | Unique identifier for the session |
| `schedule_id` | Integer | Schedule the session belongs to |
| `day_of_week` | Integer | Day the session meets, where 0 is Monday |
| `start_time` | Time | Starting time |
| `end_time` | Time | Ending time |
| `location` | String, Optional | Where the session is held; blank means the office hours' location |

Example:

```json
{
  "session_id": 401,
  "schedule_id": 301,
  "day_of_week": 0,
  "start_time": "10:00",
  "end_time": "11:00",
  "location": ""
}
```

#### Session Override

A Session Override changes one meeting of a weekly session without changing the rest of the schedule: it can move that meeting to another date, change its time or location, or cancel it. Students already in that meeting's queue keep their place.

| Property | Type | Description |
| --- | --- | --- |
| `override_id` | Integer | Unique identifier for the change |
| `session_id` | Integer | Session being changed |
| `original_date` | Date | Date the session regularly meets |
| `date` | Date | Date it meets instead |
| `start_time` | Time | Starting time for this date |
| `end_time` | Time | Ending time for this date |
| `location` | String, Optional | Location for this date; blank means the usual location |
| `is_cancelled` | Boolean | Whether this meeting is cancelled |

Example:

```json
{
  "override_id": 801,
  "session_id": 401,
  "original_date": "2026-11-23",
  "date": "2026-11-24",
  "start_time": "14:00",
  "end_time": "15:00",
  "location": "Zoom",
  "is_cancelled": false
}
```

#### Busy Time

A Busy Time is a time the professor isn't available, such as a class they teach or a meeting. It belongs to a schedule and either repeats every week (`day_of_week`) or happens once (`date`). Students see busy times on the professor's office hours calendars, with the course for a class, so they can tell when the professor is free; the note is only shown to the professor. Saving office hours that overlap a busy time shows the professor a warning but is allowed.

| Property | Type | Description |
| --- | --- | --- |
| `busy_time_id` | Integer | Unique identifier for the busy time |
| `schedule_id` | Integer | Schedule the busy time belongs to |
| `kind` | String | Class or Unavailable |
| `day_of_week` | Integer, Nullable | Day it repeats every week, where 0 is Monday |
| `date` | Date, Nullable | Date it happens once (exactly one of `day_of_week` and `date` is set) |
| `start_time` | Time | Starting time |
| `end_time` | Time | Ending time |
| `course_id` | Integer, Nullable | Course being taught, for a class |
| `note` | String, Optional | Private note, e.g. "Faculty meeting" |

Example:

```json
{
  "busy_time_id": 901,
  "schedule_id": 301,
  "kind": "Class",
  "day_of_week": 1,
  "date": null,
  "start_time": "13:00",
  "end_time": "14:15",
  "course_id": 201,
  "note": "Lecture in ISAT 136"
}
```

#### Office Hours

The Office Hours object links any number of a professor's courses (they can be added later) to a schedule, and says where the office hours are held. Students see the upcoming dates of each weekly session and can join the queue for any of them.

| Property | Type | Description |
| --- | --- | --- |
| `office_hours_id` | Integer | Unique identifier for the office hours |
| `professor_id` | Integer | Professor holding the office hours |
| `course_ids` | List of Integers | Courses the office hours are for |
| `schedule_id` | Integer | Schedule whose sessions the office hours are held on |
| `location` | String | Default location for the sessions |

Example:

```json
{
  "office_hours_id": 701,
  "professor_id": 501,
  "course_ids": [201],
  "schedule_id": 301,
  "location": "King 248"
}
```

#### Office Hour Queue

The Office Hour Queue object will store students waiting to meet with a professor during office hours. Students will be able to join a queue, view their queue status, and leave the queue. Professors will be able to view the queue, update a student’s status, and remove the student from the queue when their meeting is complete or if they did not show up.

| Property | Type | Description |
| --- | --- | --- |
| `queue_id` | Integer | Unique identifier for the queue entry |
| `office_hours_id` | Integer | Office hours the queue is for |
| `session_id` | Integer | Weekly session the queue is for |
| `session_date` | Date | Date of that session; each date has its own queue |
| `student_id` | Integer | Student waiting for office hours |
| `question` | String | Optional description of the student's question |
| `queue_position` | Integer | Student's position in the queue |
| `status` | String | Waiting, In Progress, Completed, or Cancelled |
| `joined_at` | DateTime | Date and time the student joined the queue |

Example:

```json
{
  "queue_id": 601,
  "office_hours_id": 701,
  "session_id": 401,
  "session_date": "2026-11-23",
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
* **Professor and Schedule:** A professor can create multiple schedules. Each schedule belongs to one professor.
* **Schedule and Schedule Session:** A schedule has multiple weekly sessions. Each session belongs to one schedule.
* **Professor and Office Hours:** A professor can hold multiple sets of office hours. Each belongs to one professor.
* **Course and Office Hours:** Office hours can be for multiple courses, and a course can have multiple sets of office hours (many-to-many).
* **Schedule and Office Hours:** A schedule can be reused by multiple sets of office hours. Each set of office hours follows one schedule.
* **Schedule Session and Session Override:** A session can have one change per date it meets. Each change belongs to one session.
* **Schedule and Busy Time:** A schedule can have multiple busy times. Each busy time belongs to one schedule, and can optionally name one of the professor's courses.
* **Session and Office Hour Queue:** Each date a session meets has its own queue for each set of office hours. Each queue entry belongs to one office hours, session, and date.
* **Student and Office Hour Queue:** A student can join multiple office hour queues. Each queue entry is associated with one student.

These relationships allow the application to display professors, courses, schedules, office hours, and student queues without storing duplicate information.

## Claims

Draft your expectation of which [claims](./claims.md) you will make for your project.

References are optional, but you may include "Works Cited" if that simplifies the explanation.

> **NOTE:** Do this in the [Google Doc](https://docs.google.com/document/d/1YMpMzVhi1XkRBgWJaXpAU0GvltiSLauAduuuovv3Hs0/edit?tab=t.0). It will be easier to keep track of who did what there.

NOTE: THIS IS A LIST OF POSSIBLE CLAIMS TO IMPLEMENT
WE MAY NOT DO ALL OF THEM
Requirements: All Basic, 10 Intermediate, 2 Stretch

## Basic Claims

### Core Application Structure

- **B10: Application has a front page** - Landing page that loads successfully  
  *Assessment: Homepage URL loads without errors and displays content*
- **B20: Application has navigation** - Menu or navigation system linking multiple pages  
  *Assessment: Navigation menu visible on multiple pages with working links*
- **B30: Application uses Django admin interface** - Admin panel accessible and functional for all models  
  *Assessment: /admin/ URL accessible, can log in, all models visible and manageable*
- **B40: Application has 3 distinct models** - At least three different Django models with appropriate fields, other than User  
  *Assessment: Three custom models defined in models.py with meaningful fields*
- **B50: Models are stored in database** - Data persists between sessions using Django ORM  
  *Assessment: Data added through app persists after server restart*
- ***B60: Application handles 404 errors gracefully** - Custom 404 page or appropriate error handling  
  *Assessment: Invalid URLs show custom 404 page or appropriate error message*
- ***B70: Models have meaningful relationships** - Foreign keys, many-to-many, or one-to-one relationships implemented  
  *Assessment: At least one relationship defined between models and functioning*
- ***B80: Application has proper URL routing** - Clean, meaningful URLs using Django's URL patterns  
  *Assessment: URLs are readable and follow RESTful conventions*

### User Interface & Templates

- **B90: Application uses Django templates** - HTML rendered using Django's template system  
  *Assessment: Pages use .html templates in templates/ directory with Django template syntax*
- **B100: Templates use template inheritance** - Base template with child templates extending it  
  *Assessment: Base template exists and at least 2 templates extend it using {% extends %}*
- ***B110: Application has consistent styling** - CSS applied across multiple pages with cohesive design  
  *Assessment: CSS file linked and consistent styling visible across 3+ pages*
- ***B120: Forms are styled and user-friendly** - Form inputs have labels, styling, and clear layout  
  *Assessment: Forms have proper labels, styling, and submit buttons*
- ***B121: Application meets automated a11y checks** - Passes [WAVE](https://wave.webaim.org/)
  *Assessment: Forms have proper labels, styling, and submit buttons*
  

### CRUD Operations

*Note: CRUD operations do not need to be implemented for all models, but at least one model must have full CRUD functionality. Make your interfaces as natural as possible -- not just forms and tables, for instance.*

- **B130: Create functionality works** - Users can add new records through the web interface  
  *Assessment: Can create new records via web form, data appears in database*
- **B140: Read functionality works** - Users can view lists and details of records  
  *Assessment: Can view list of records and individual record details*
- **B150: Update functionality works** - Users can edit existing records through the web interface  
  *Assessment: Can edit existing records via web form, changes persist*
- **B160: Delete functionality works** - Users can remove records through the web interface  
  *Assessment: Can delete records via web interface, records removed from database*

### Authentication & Security

- **B170: Application has user login/logout** - Users can sign in and out of the system  
  *Assessment: Login/logout forms work, user session maintained*
- **B180: Application enforces authentication** - Some pages require login to access  
  *Assessment: At least one page redirects to login when accessed anonymously*
- ***B190: Application has basic security measures** - CSRF protection and secure forms  
  *Assessment: Forms include {% csrf_token %} and CSRF middleware enabled*

---

## Intermediate Claims

- **I20: Application has search functionality** - Users can search and filter content  
  *Assessment: Search form returns relevant results, filters work*
- **I30: Application has user profiles** - Users can view and edit their profile information  
  *Assessment: User profile page exists and is editable*
- **I40: Application has pagination** - Large lists are broken into pages for better UX  
  *Assessment: Lists with 10+ items show pagination controls*
- **I50: Application validates user input** - Form validation with appropriate error messages  
  *Assessment: Forms show error messages for invalid input*
- **I60: Application has data import/export** - Ability to import data from files or export data  
  *Assessment: Can import/export data via CSV, JSON, or similar format*
- **I89: Application passes manual a11y testing** - Tested via [Accessibility Insights for Web](https://microsoftedge.microsoft.com/addons/detail/accessibility-insights-fo/ghbhpcookfemncgoinjblecnilppimih)
  *Assessment: repo includes a document detailing the manual testing completed, efforts/commits/changes required to resolve issues, and results of final testing*
- ***I90: Application is mobile-responsive** - Works well on mobile devices and tablets  
  *Assessment: App layout adapts to mobile screen sizes (test at 375px width)*
- **I100: Application has in-app documentation** - Help pages, tooltips, or user guides within the app  
  *Assessment: Help content accessible within app interface*
- **I110: Application has advanced forms** - Multi-step forms, dynamic forms, or complex form widgets  
  *Assessment: Forms use advanced widgets or multi-step functionality*
- **I130: Application has data visualization** - Charts, graphs, or other visual data representations  
  *Assessment: Data displayed in charts/graphs using libraries like Chart.js*
- **I140: Application implements permissions system** - Fine-grained permissions beyond basic authentication  
  *Assessment: Different user types have different access levels*
- **I150: Application has bulk operations** - Users can perform actions on multiple records at once  
  *Assessment: Can select and act on multiple items simultaneously*
- ***I180: Application has comprehensive logging** - Detailed logging system for debugging and monitoring  
  *Assessment: Application events logged to files or console*

---

## Stretch Claims

- **S20: Application is a Single Page Application (SPA)** - Dynamic frontend with client-side routing  
  *Assessment: SPA functionality with client-side routing and dynamic content loading*
- **S30: Application uses WebSockets** - Real-time features like chat, live updates, or notifications  
  *Assessment: Real-time functionality working with WebSocket connections*
- **S40: Application has advanced user roles** - Multiple user types with different permissions and capabilities  
  *Assessment: 3+ distinct user roles with different interface/functionality*
- **S70: Application canvas Canvas API** - makes meaningful use of (Instructure's) Canvas API
  *Assessment: External API data displayed and functional in app*
- **S80: Notifications (via Push)** - uses [push notifications](https://developer.mozilla.org/en-US/docs/Web/API/Push_API) meaningfully
  *Assessment: Push permissions are requested and meaningful push notification is sent/received successfully*
- **S81: 3P Auth - “Social” Sign In/“Single Sign On” (provide your users the option to register and sign in with a thirdparty account) Assessment: Users with existing account on third party service (e.g. google, canvas.jmu.edu, github can register and sign in to the app.)
- **S110: Application has LLM integration** - Uses large language models (e.g., GPT) for advanced text generation, summarization, or conversation  
  *Assessment: LLM API integrated and providing text generation functionality*
 	- *Note: You will need to find a free tier or educational access to an LLM API*
