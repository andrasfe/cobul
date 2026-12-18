       IDENTIFICATION DIVISION.
       PROGRAM-ID. ONEREAD.
      * Every input comes through one routine with one READ; whoever
      * performs it takes what it needs from the record.  For the
      * tests of direct.py: which read an item came from is told by
      * where the routine was performed from, not by the READ; and
      * when one more record is read early, what was prepared for the
      * later reads has to stay with them.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-TEXT          PIC X(4).
           05 IN-NUM           PIC 9(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  HEAD-TEXT           PIC X(4).
       01  HEAD-NUM            PIC 9(4).
       01  MORE-TEXT           PIC X(4) VALUE SPACES.
       01  BODY-TEXT           PIC X(4).
       01  BODY-NUM            PIC 9(4).
       01  LAST-NUM            PIC 9(4).
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM NEXT-RECORD
           MOVE IN-TEXT TO HEAD-TEXT
           MOVE IN-NUM  TO HEAD-NUM
           IF HEAD-TEXT = 'MORE'
              PERFORM NEXT-RECORD
              MOVE IN-TEXT TO MORE-TEXT
           END-IF
           PERFORM NEXT-RECORD
           MOVE IN-TEXT TO BODY-TEXT
           MOVE IN-NUM  TO BODY-NUM
           PERFORM NEXT-RECORD
           MOVE IN-NUM  TO LAST-NUM
           IF HEAD-NUM > 100
              DISPLAY 'A LARGE HEAD'
           END-IF
           IF BODY-TEXT = 'STOP'
              DISPLAY 'STOPPED'
           ELSE
              IF BODY-NUM > HEAD-NUM
                 DISPLAY 'BODY OVER HEAD'
              END-IF
              IF MORE-TEXT = 'LAST' AND BODY-TEXT = 'GO'
                 DISPLAY 'MORE, AND GO'
              END-IF
           END-IF
           IF LAST-NUM = 7
              DISPLAY 'SEVEN AT THE END'
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       NEXT-RECORD.
           READ IN-FILE
              AT END MOVE SPACES TO IN-REC
           END-READ.
