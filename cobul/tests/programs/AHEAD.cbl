       IDENTIFICATION DIVISION.
       PROGRAM-ID. AHEAD.
      * A routine that looks at the next record to see whether it
      * belongs to the one before (a note), and keeps it for whoever
      * asks next when it does not.  For the tests of direct.py: what
      * a step tests was read one record back, not last: the last
      * thing read before the test is the record that was looked at
      * ahead and is still held.  Each step goes on only when its
      * record says so, and the end is reached through all of them.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-LINE             PIC X(20).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  IN-REC.
           05 IN-KIND          PIC X(4).
           05 IN-CODE          PIC X(2).
           05 IN-NUM           PIC 9(4).
           05 FILLER           PIC X(10).
       01  HELD-REC            PIC X(20).
       01  HELD-FLAG           PIC X VALUE 'N'.
       01  END-FLAG            PIC X VALUE 'N'.
       01  STEP-CODE.
           05 STEP-CODE-1      PIC X.
           05 STEP-CODE-2      PIC X.
       01  STEP-NUM            PIC 9(4).
       01  NOTES               PIC 9(4) VALUE 0.
       01  DONE-STEPS          PIC 9(4) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM FIRST-STEP
           PERFORM SECOND-STEP
           PERFORM THIRD-STEP
           IF DONE-STEPS = 3
              DISPLAY 'ALL THREE'
              IF NOTES > 1
                 DISPLAY 'WITH NOTES'
              END-IF
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       FIRST-STEP.
           PERFORM NEXT-RECORD
           IF END-FLAG = 'Y'
              MOVE '10' TO IN-CODE
           END-IF
           MOVE IN-CODE TO STEP-CODE
           PERFORM LOOK-AHEAD
           IF STEP-CODE = '00'
              ADD 1 TO DONE-STEPS
           ELSE
              DISPLAY 'FIRST STEP: ' STEP-CODE
              GO TO GIVE-UP
           END-IF.
       SECOND-STEP.
           PERFORM NEXT-RECORD
           IF END-FLAG = 'Y'
              MOVE '10' TO IN-CODE
           END-IF
           MOVE IN-CODE TO STEP-CODE
           MOVE IN-NUM  TO STEP-NUM
           PERFORM LOOK-AHEAD
           IF STEP-CODE = '00' OR '04'
              ADD 1 TO DONE-STEPS
              IF STEP-NUM > 500
                 DISPLAY 'A LARGE SECOND'
              END-IF
           ELSE
              DISPLAY 'SECOND STEP: ' STEP-CODE
              GO TO GIVE-UP
           END-IF.
       THIRD-STEP.
           PERFORM NEXT-RECORD
           IF END-FLAG = 'Y'
              MOVE '10' TO IN-CODE
           END-IF
           MOVE IN-CODE TO STEP-CODE
           PERFORM LOOK-AHEAD
           IF STEP-CODE-1 = '0'
              ADD 1 TO DONE-STEPS
              IF STEP-CODE-2 = '7'
                 DISPLAY 'DONE, WITH A SEVEN'
              END-IF
           END-IF.
       NEXT-RECORD.
           IF HELD-FLAG = 'Y'
              MOVE HELD-REC TO IN-REC
              MOVE 'N' TO HELD-FLAG
           ELSE
              IF END-FLAG = 'N'
                 READ IN-FILE INTO IN-REC
                    AT END
                       MOVE 'Y' TO END-FLAG
                       MOVE SPACES TO IN-REC
                 END-READ
              END-IF
           END-IF.
       LOOK-AHEAD.
           PERFORM NEXT-RECORD
           IF END-FLAG = 'N'
              IF IN-KIND = 'NOTE'
                 ADD 1 TO NOTES
                 GO TO LOOK-AHEAD
              ELSE
                 MOVE IN-REC TO HELD-REC
                 MOVE 'Y' TO HELD-FLAG
              END-IF
           END-IF.
       GIVE-UP.
           CLOSE IN-FILE
           STOP RUN.
