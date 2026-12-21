       IDENTIFICATION DIVISION.
       PROGRAM-ID. DOORMAN.
      * A round of sixty doors.  At each door the round looks through
      * the reports for the one that bears that door's number, going
      * past any other; when the reports are at their end the door is
      * taken as locked, and so is every door after it.  A report more
      * is of no use by itself: it has to be the one the door at hand
      * is looking for.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT REPORT-FILE ASSIGN TO 'REPORTS'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS REPORT-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  REPORT-FILE.
       01  REPORT-REC.
           05 REP-DOOR         PIC X(8).
           05 REP-STATE        PIC X.
           05 REP-NOTE         PIC X.
           05 REP-MINUTES      PIC 9(3).
       WORKING-STORAGE SECTION.
       01  REPORT-ST           PIC XX.
       01  NO-MORE             PIC X VALUE 'N'.
       01  FOUND-IT            PIC X VALUE 'N'.
       01  DOOR                PIC 9(3) VALUE 0.
       01  DOOR-NAME.
           05 FILLER           PIC X(5) VALUE 'DOOR-'.
           05 DOOR-NAME-NO     PIC 9(3).
       01  DOOR-STATE          PIC X VALUE 'L'.
       01  DOOR-NOTE           PIC X VALUE SPACE.
       01  DOOR-MINUTES        PIC 9(3) VALUE 0.
       01  OPEN-DOORS          PIC 9(3) VALUE 0.
       01  SLOW-DOORS          PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT REPORT-FILE
           PERFORM ONE-DOOR VARYING DOOR FROM 1 BY 1 UNTIL DOOR > 60
           IF OPEN-DOORS > 0
              DISPLAY 'DOORS WERE LEFT OPEN'
           END-IF
           CLOSE REPORT-FILE
           STOP RUN.
       ONE-DOOR.
           MOVE DOOR TO DOOR-NAME-NO
           PERFORM FIND-REPORT
           IF DOOR-STATE = 'O'
              ADD 1 TO OPEN-DOORS
           END-IF
           IF DOOR-MINUTES > 30
              ADD 1 TO SLOW-DOORS
           END-IF
           IF DOOR = 17
              IF DOOR-STATE = 'A'
                 DISPLAY 'THE ALARM AT THE VAULT'
              ELSE
                 DISPLAY 'THE VAULT IS QUIET'
              END-IF
           END-IF
           IF DOOR = 41
              IF DOOR-NOTE = 'K'
                 DISPLAY 'A KEY WAS LEFT AT THE ARCHIVE'
              END-IF
           END-IF
           IF DOOR = 58
              EVALUATE DOOR-STATE
                 WHEN 'O'
                    DISPLAY 'THE BACK GATE IS OPEN'
                 WHEN 'A'
                    DISPLAY 'THE BACK GATE RANG'
                 WHEN OTHER
                    CONTINUE
              END-EVALUATE
           END-IF.
       FIND-REPORT.
           MOVE 'L' TO DOOR-STATE
           MOVE SPACE TO DOOR-NOTE
           MOVE 0 TO DOOR-MINUTES
           MOVE 'N' TO FOUND-IT
           PERFORM UNTIL NO-MORE = 'Y' OR FOUND-IT = 'Y'
              READ REPORT-FILE
                 AT END
                    MOVE 'Y' TO NO-MORE
                 NOT AT END
                    IF REP-DOOR = DOOR-NAME
                       MOVE 'Y' TO FOUND-IT
                       MOVE REP-STATE TO DOOR-STATE
                       MOVE REP-NOTE TO DOOR-NOTE
                       IF REP-MINUTES IS NUMERIC
                          MOVE REP-MINUTES TO DOOR-MINUTES
                       END-IF
                    END-IF
              END-READ
           END-PERFORM.
