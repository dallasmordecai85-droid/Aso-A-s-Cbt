# CBT Exam System (offline, runs on your own network)

Subjects: Chemistry, Physics, Mathematics, Biology (more can be added by uploading questions with a new subject name).

## Run it
1. Install Python 3.9+.
2. In PyCharm open this folder, then in the Terminal run:
   `pip install -r requirements.txt`
   `python app.py`
   (On Windows you can also double-click `run_cbt.bat`.)
3. The terminal prints two addresses. On the server PC use `http://127.0.0.1:5000`.
   Students on other computers open `http://<server-ip>:5000` in a browser.

## Use it without internet
- Connect the server PC and student PCs to the same router or WiFi hotspot (no internet needed).
- If students cannot connect, allow Python through the Windows Firewall (private networks) on the server PC.

## Teacher workflow
1. Log in with `admin` / `admin123`, then change the password on the dashboard.
2. Students page: upload a names file (columns `full_name` and `class`, see `static/sample_names.csv`) or type the names, click "Create and show login slips" (random passwords), then print the slips or download the Excel list. Passwords are visible only at that moment. You can also add one student or upload a file (`static/sample_students.csv` format).
3. Dashboard: upload questions with a `class` column (format in `static/sample_questions.csv`), or type the class in the box when the file has none. Questions are kept separately for each class.
4. Create an exam: choose the subject AND class, the **type of exam** (Objective only, Objective + Theory, or Theory only), the number of questions and the minutes. Only students of that class see it and get its questions. Each student gets a different random question and option order.
5. After the test: Results page, filter by subject or exam, then "Download Excel". The file has one sheet per subject.
6. "Allow retake" clears a result (e.g. after a power cut). Students who close the browser without submitting are marked automatically when their time runs out.

Students never see their scores. After submitting they only see a thank-you message, and only the teacher sees results (Results page and Excel).

## Teachers and the administrator
- Only the administrator (the `admin` account) sees everything and changes anything: students, passwords, subjects, questions, exams, results and teacher accounts.
- The **Teachers** page creates one login per teacher and ticks the subjects that teacher may mark. A subject teacher sees only the **Marking** page, only for their own subjects, and cannot change any login details, including their own. The administrator changes or removes them there.
- Several teachers can mark at the same time. If two open the same student, the second save is refused with a message so nobody's marks are overwritten silently.

## Logins and classes
- Usernames follow the class: SS3001, SS3002 ... for SS3 and JSS1001 ... for JSS1, numbered separately for each class. A typed prefix replaces the class code.
- **New passwords**: choose one class (for example SS3), all junior classes (JSS) or all senior classes (SS), then print the slips. Leave it empty to change everyone. Old passwords stop working at once.
- The login page has a **Show password** tick box. The Marking, Students and Results pages can all be filtered by class, including all junior or all senior classes together.

## Subjects (no coding needed)
- The **Subjects** page adds new subjects (one per line, for example when the ministry adds one), renames them, and removes unused ones. Four starter subjects are created on the first run, and you can rename or remove them.
- After adding a subject, upload its questions from the dashboard. If a question file has no subject column, choose the subject in the upload box. A file that uses a new subject name also creates it automatically; capital letters do not matter.
- A subject that still has questions or exams cannot be removed, so nothing is lost by accident. Renaming keeps all its questions and results.

## Analytics (how the class and the questions performed)
- Open **Analytics**, choose a finished exam and click **Analyse**. You see the average, median, highest, lowest, pass rate (you set the pass mark), WAEC-style grades with a bar chart, how the scores are spread, and a ranked list where students with equal marks share a position.
- **Question analysis** (hardest first): the share who got each objective question right, the share who chose A, B, C and D, how many skipped it, and a "quality" figure comparing the strongest and weakest students. A question is flagged when most students chose the same wrong option (the answer key may be wrong) or when weaker students did better than stronger ones. Questions are judged only when at least 10 students had them.
- Theory questions show the average mark, how many got full marks and how many got zero. If the question file has a **topic** column, a table shows the weakest topics. Uploading the same file again with a topic column fills the topics in without duplicates.
- Click a student's name for their results in every subject, with the class average and their position in each exam. **Compare classes and terms** lists every exam of a subject in date order, and compares classes.
- **Download Excel** gives the same tables in one workbook. **Print** makes a clean page for staff meetings.
- The administrator sees everything. A subject teacher sees only their own subjects. Students never see analytics.
- The grade bands (A1 at 75% and so on) are listed at the top of `analytics.py`.

## Running without Python (stand-alone app)
- Build the app once on a Windows computer that has Python: double-click `build_windows_app.bat` (it needs internet once). If it cannot find Python, open the PyCharm Terminal and run:
    pip install -r requirements.txt pyinstaller
    pyinstaller --noconfirm --clean cbt_portal.spec
- The finished app is the folder `dist\CBT_Portal`. Copy that whole folder to any Windows computer; it needs no Python, PyCharm or internet. Double-click `CBT_Portal.exe`. See `README_APP.txt` (copied into the folder) for the firewall step, where the data lives, updating and moving to another computer.
- Your data (database, backups, login key) is kept in a `data` folder beside the program, apart from the program files, so the program can be replaced by a newer one without touching it.
- `build_app.sh` does the same on macOS or Linux (the app is made for the system you build on).

## Backups and security
- The portal copies the database into a `backups` folder at start-up and every few hours, keeping the newest 30. The admin Dashboard also has **Download a backup now** (the file holds every student's data, so keep it private).
- Each installation creates its own random private key (`secret.key`) for logins; do not share it. The old fixed key written in the code is gone.
- On the Dashboard, the card **Address for students** shows what students must type in their browsers.

## Objective + theory exams (like WAEC)
- Upload theory questions in the same file as objective ones: add a `type` column (`objective` or `theory`), a `marks` column and an optional `guide` column (your marking guide). Theory rows leave A to D and answer empty. See `static/sample_questions_with_theory.csv`.
- When you create an exam, choose "Objective + Theory". Students answer Section A (objective) and then type Section B (theory) in the same sitting, with one timer. Typed answers are saved automatically.
- The system marks the objective part. You mark the theory part on the **Marking** page: it shows the student's answer next to your guide, and "Save and go to next student" takes you through the class.
- Results show Objective, Theory and Total. Until the theory is marked the total says Pending. "Marks per objective question" lets you weight the sections, for example 2 marks each.

## Making an exam from questions you choose
- On the **Questions** page, filter by one subject and one class, tick the questions you want (objective and theory can be mixed), and click **Make an exam from ticked questions**. Give the exam a title and time and click **Create exam**.
- Every student of that class gets exactly those questions, in a different order for each student. Other questions in the bank are not used, so several papers for one class can live side by side.
- A chosen question cannot be deleted while students are writing that exam.

## Keeping the exam list tidy
- **Exams** page: filter by status, subject, class or title; close or reopen exams; tick several.
- **Archive** hides an exam from the lists and from students but keeps all its results. "Archive all closed exams" clears the list in one click.
- **Delete** removes an exam together with its results, so download the results Excel first. An exam that students are writing right now cannot be deleted.

## Removing and fixing things
- Questions page: tick questions and click "Delete ticked questions", delete one, or (after choosing a subject AND class) delete all of them. "Edit" fixes the wording, options, answer or class. Finished results keep their scores. Questions of an exam that students are writing right now cannot be deleted until it ends.
- Students page: "Edit / reset password" changes a student's name, username, class or password (or gives a new random password and shows a slip). Remove one student, tick several, or remove a whole class. A removed student's exam results are deleted too, so download the results Excel first.

## Files (one per component)
- `database.py`: Component 1, tables (SQLite file `cbt.db`, created on first run)
- `upload.py`: Component 2, question upload and question bank
- `exam_engine.py`: Component 3, creating exams and shuffling questions/options per student
- `student_exam.py`: Component 4, student exam pages, saving answers, result page
- `marking.py`: Component 5, marking (objective by the system)
- `theory.py`: Component 7, the teacher marks typed theory answers
- `exams.py`: exam list, archive and delete
- `subjects.py`: add, rename and remove subjects
- `teachers.py`: teacher accounts limited to their subjects
- `analytics.py`: Component 8, class statistics, grades, ranking and question analysis
- `paths.py`, `backup.py`: where the data lives, the private login key, automatic backups
- `cbt_portal.spec`, `build_windows_app.bat`, `build_app.sh`, `allow_network_access.bat`, `README_APP.txt`: turn the portal into a stand-alone app
- `results.py`: Component 6, filter scores by subject and export to Excel
- `students.py`, `teacher.py`, `auth.py`: student accounts, teacher dashboard, login
- `utils.py`: small shared helpers
- `app.py`: start here (`python app.py`), it joins everything together
- `templates/`: web pages, `static/`: sample files, school photo (`school.jpg`) and logo (`logo.jpg`). Replace these two files to change the pictures.

Back up `cbt.db` regularly. Set a private key with the CBT_SECRET environment variable.


## Upgraded release notes
- Modern responsive UI refresh with improved card, table, and navigation styling.
- Offline Matplotlib analytics charts: question accuracy, answer-option distribution, and topic mastery.
- Admin can release/withdraw individual submitted exam results. Release is blocked until theory marking is complete when an exam includes theory.
- Students see a released subject performance snapshot and per-exam feedback, including chosen/correct objective answers and theory marking guides where provided.
- Teacher analytics remains restricted to the teacher's assigned subject scope.

**Windows EXE note:** the source project and build scripts are included. The Windows executable itself is not built in this Linux environment; run `build_windows_app.bat` on Windows to create the standalone app.


## Student identity photos and worked solutions (upgrade)
- Admins can upload a student's identity/passport photo from Students → Edit student (JPG/JPEG/PNG/WEBP, max 5 MB).
- The photo is stored in data/student_photos separately from the program files and shown on the exam-taking screen with the student's name, username, and class.
- Objective questions have a Worked solution / explanation field in the question editor. Students see it only after the teacher releases the result/review. Use it to show calculation steps, formulas, substitutions, units, and reasoning—not just the correct letter. Objective CSV uploads also accept a `guide` column.
- Existing databases are migrated by adding the photo-path column; existing records and results are not deleted. Back up the database before upgrading.

## Native Windows desktop window
Use `build_windows_desktop.bat` to package the portal into a native desktop window. It still allows students to connect over the same local network. The persistent `data` folder is kept separate from app code.

## Analytics Intelligence upgrade (December 2026)
The teacher Analytics page now links to **Analytics Intelligence**, a cross-exam view with:
- Topic mastery aggregated across submitted objective responses (based on the question's topic tag).
- Student growth history (first score, latest score, overall average, and number of assessments).
- Early-support signals for recent average below 50% and/or a drop of 15 percentage points over recent assessments. These are prompts for review, not student labels.
- A teacher intervention log: assign a support action, topic and optional review date; update status (Planned / In progress / Completed) and record the reassessment outcome.
- Subject-teacher scope is enforced for both analytics and intervention records.
The intervention records are stored in a new SQLite table created during the normal database initialization; existing records are preserved.


## Hosting on Render
See `RENDER_DEPLOYMENT_GUIDE.md`. The included `render.yaml` configures Gunicorn and a persistent disk for SQLite data and uploads. A paid Render web service is required for this SQLite deployment.
