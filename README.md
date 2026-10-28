# Final Project Plan

(Just write your [Plan](https://w3.cs.jmu.edu/cs347/f26/project/plan/) right here in this README. You can edit this file however you like.)

## Sketch

Your **design sketch** must...
NOTE: THE DESIGN SKETCH IS LOCATED IN THE SKETCH FOLDER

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

"How We Intend to Make the Office Hours Experience Better"
Team Name: GTG
Team Members: Philip, Kevin, Nolan, Gideon

Purpose:
* The purpose of our application is to make it easier for professors to hold office hours, and for students to attend them. As it stands now, each professor can hold office hours whenever and however they please. This may work for the professor, but it makes it hard on the students who must keep track of where and when the office hours are for every professor they have. Furthermore, professors may advertise or display their office hours differently, and with varying levels of detail on how they are conducted. This makes it difficult for students to find information about each one and know what to expect before attending. While this problem may seem trivial, it stands as an unnecessary obstacle for students to attend office hours. Especially when you consider that, in the modern day, students are already less likely to attend, due to tools like generative AI guiding them through solutions or even solving the problems for them. Our application aims to give students easy access to all of their professor’s office hours, while still giving professors the freedom to customize their own office hours as they please. Students can easily look up and reserve a spot in a professor's office hours. Professors can customize and provide information on how they want their office hours to work. This eliminates any headaches from either party, as all the information and services for students are in one place and the professor can simply reference the app when telling students where to find their office hours. Furthermore, the app can promote student-professor interactions, encouraging students to come to office hours and ask questions as opposed to turning to unverified tools/sources that may provide incorrect information.

Users:
* The application serves two primary users: professors and students. Each interacts with office hours from a different side, so the app gives each group its own tools while keeping all information in one shared place.
* Professors need to manage both their office hours configuration and their office hours schedule. The configuration defines how their office hours work: whether students reserve time slots or join a first-come, first-served queue, where sessions take place (in person, online, or both), how long each slot lasts, and a description of what students should expect and prepare. This preserves each professor’s freedom to run office hours their own way while presenting the information consistently. The schedule has two parts. The future schedule lets professors set recurring weekly hours, add one-time sessions, and cancel or reschedule sessions, with affected students notified automatically. The live queue lets professors see who is waiting and why, call the next student, and mark students as helped or absent.
* Students need to be able to search for professors and their office hours, and to view the sessions they have reserved. Searching/filtering by professor name or course shows each professor’s times, location, and format, and lets students reserve a slot or join a queue. A personal view lists their upcoming reservations, shows their position in any live queue, and allows them to cancel if plans change.


Features:
* Student: The core features for the student are to create an account and schedule/view information on a professor's office hours(OH) of their choosing. Students can create an account using their provided JMU email and provide information via a profile section that can be seen by the professors. Students will also have the opportunity to link their account with canvas so their data, classes, etc. can be populated seamlessly from there. 

Once logged in, a student can search for a professor and view their profile as well as their calendar, which will have their scheduled office hours listed. Clicking on an available time slot or “block” will bring up the information on that block. For example, if a professor has office hours from 10-11 am on Monday, 10/26, that time period is considered a “block” of office hours. Clicking on that block will show you where the OH are taking place, what class (if applicable), how many people have signed up and for what “sub-block” of time (if applicable), and general guidelines for what the professor expects and how they personally like to conduct their office hours. For example some professors may only want to go over test questions, or homework assignments, while others are fine with working through a problem together.

When a student finds a block that works for them they can reserve a spot if there is one available. They will have a few fields to fill out including a brief title on what they want to discuss and a longer description of what exactly they are having trouble with. There will also be a few optional fields like a private or public option, where a student can request to have a private “closed door” meeting with a professor if they want to discuss something personal. Upon locking in their spot they will receive an email or text confirming their spot in the block and they will receive reminders at their convenience. They can view the OH they signed up for at any time and can see how many students are ahead of them in the queue (if allowed by the prof.).

* Professor: The core features for the professor are to create an account and input/create an office hours schedule that is to their liking and will be automatically displayed to the student body. The professor will be able to create an account and input basic information into a profile similar to the student. They can link their canvas account if they so choose.

Once logged in the professor can create or edit their schedule. They can view a calendar for the current week and create “blocks” of time that they want their office hours to be and on what day of the week. They can make a weekly schedule, i.e. same schedule every week, but they can still add/delete office hours from each day/week as necessary. There will also be integration with some other calendar apps so that a professor can add their office hours to their personal calendar seamlessly. 

When creating an office hour “block” the professor has many options. They can choose the date and time, how long or short the block is (in minutes), whether they want students to pick a “sub-block” of time in that block, i.e. reserve a 15min sub-block of time out of the 1 hour long block of OH, or if they want a simple queue, etc. Professors can decide whether anyone can come to their office hours or if only certain classes/sections of students can sign up for a particular block. There is also no time limit to when they can edit their office hours so if they have to make a change last minute, they can do so and the app will automatically notify all of the relevant parties. Professors will be able to view who signed up to their office hours, for what block, and the details of why they reserved their spot. They will also be able to modify the status of a student signed up to a block. For example, if a student only had a quick question and has already left, then the professor can mark the student as “done” in the app and notify the next person in line that they can show up early.

Data:
* Hello


## Claims

Draft your expectation of which [claims](./claims.md) you will make for your project

References are optional, but you may include "Works Cited" if that simplifies the explanation.

DO THIS IN THE GOOGLE DOC. IT WILL BE EASIER TO KEEP TRACK OF WHO DID WHAT THERE.
Link: https://docs.google.com/document/d/1YMpMzVhi1XkRBgWJaXpAU0GvltiSLauAduuuovv3Hs0/edit?tab=t.0