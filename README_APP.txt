CBT PORTAL - STAND-ALONE APP
============================

You do NOT need Python, PyCharm or an internet connection to run this app.

START
1. Double-click the app EXE. The portal opens in its own desktop window (no separate browser needed).
2. Log in as  admin  with the password  admin123  and change the password straight away.
3. Keep the black window open while students are writing. Closing it stops the portal.

LET STUDENTS CONNECT (first time only)
1. Right-click  allow_network_access.bat  and choose "Run as administrator". This lets phones and
   computers on the same WiFi or router reach the portal.
   (Or click "Allow access" when Windows asks about the firewall the first time you start the app.)
2. On the admin Dashboard the card "Address for students" shows what students must type,
   for example  http://192.168.0.100:5000
3. Students must be on the same WiFi / router as this computer. No internet is needed.

YOUR DATA
- Everything is kept in the folder  data  next to ASO_AS_CBT_EXAM_PREP.exe:
     cbt.db      all students, questions, exams and results
     backups     automatic copies of cbt.db, made every few hours
     secret.key  keeps logins private - do not share it
- Back up the data folder, or use "Download a backup now" on the Dashboard, and keep a copy on a flash drive.

MOVE TO ANOTHER COMPUTER
- Copy the whole ASO_AS_CBT_EXAM_PREP folder. To keep your data, copy the data folder too.

UPDATE TO A NEWER VERSION
- Replace everything EXCEPT the folder  data . Your students, questions and results stay.

IF THE DATA FROM PYCHARM MUST COME ALONG
- Stop the portal, copy your old  cbt.db  into the  data  folder (replace the new empty one), start again.

WINDOWS WARNINGS
- Windows may say "Windows protected your PC" because the app is new and unsigned.
  Click "More info" and then "Run anyway". Antivirus programs sometimes also ask about it.

NEW IN THIS UPDATE
- Fixed student passport-photo serving (session import) and retained upload/validation.
- Analytics charts now include explicit interpretation notes and clearer answer-choice distribution labels; the question-level table provides exact correct counts, option counts, skips and percentages.
- Admins and subject teachers can publish pre-exam study notes. Subject teachers are limited to their assigned subjects. Notes can target a class or all classes and appear on students' dashboard.
- SQLite migration creates student_notes automatically without deleting existing student/exam records.

NATIVE WINDOWS DESKTOP BUILD
========================
To build the desktop-window edition from source, double-click build_windows_desktop.bat. This creates dist\ASO_AS_CBT_EXAM_PREP with the native app executable. The app uses a WebView2 window and still serves the exam portal to students over the local network.

Keep the data folder next to the executable. Do not delete or overwrite it during updates.
