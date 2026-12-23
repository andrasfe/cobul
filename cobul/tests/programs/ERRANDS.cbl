       IDENTIFICATION DIVISION.
       PROGRAM-ID. ERRANDS.
      *> Errands are run by whoever is asked, and each asks the next one
      *> with a word of its own.  The last one's work is done only for
      *> the word "FAR", which is passed on from hand to hand and is
      *> said by the first of them alone, for one key; the four who
      *> stand in between do so only when the one before has nodded.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT SLIPS ASSIGN TO "SLIPS"
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS SLIP-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  SLIPS.
       01  SLIP.
           05  SLIP-KEY            PIC 9(4).
           05  SLIP-WEIGHT         PIC 9(3).
       WORKING-STORAGE SECTION.
       01  SLIP-STATUS             PIC XX.
       01  AT-END                  PIC X VALUE "N".
       01  NODS.
           05  NOD-1               PIC X VALUE "N".
           05  NOD-2               PIC X VALUE "N".
           05  NOD-3               PIC X VALUE "N".
           05  NOD-4               PIC X VALUE "N".
       01  WORD-SAID               PIC X(4) VALUE "NEAR".
       01  WORD-HEARD              PIC X(4) VALUE SPACES.
       01  WORD-DONE               PIC X(4) VALUE SPACES.
       01  STEPS                   PIC 9(5) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-LINE.
           OPEN INPUT SLIPS.
           PERFORM UNTIL AT-END = "Y"
               READ SLIPS
                   AT END MOVE "Y" TO AT-END
                   NOT AT END PERFORM ONE-SLIP
               END-READ
           END-PERFORM.
           CLOSE SLIPS.
           DISPLAY "STEPS " STEPS.
           STOP RUN.
       ONE-SLIP.
           PERFORM LAST-ONE.
           IF NOD-4 = "Y"
               MOVE "FAR" TO WORD-SAID
           END-IF.
           IF NOD-3 = "Y"
               MOVE "Y" TO NOD-4
           END-IF.
           IF NOD-2 = "Y"
               MOVE "Y" TO NOD-3
           END-IF.
           IF NOD-1 = "Y"
               MOVE "Y" TO NOD-2
           END-IF.
           IF SLIP-KEY = 4711
               MOVE "Y" TO NOD-1
           END-IF.
       LAST-ONE.
           MOVE WORD-SAID TO WORD-HEARD.
           PERFORM PASS-ON.
           IF WORD-DONE = "FAR"
               PERFORM FAR-WORK
           ELSE
               ADD 1 TO STEPS
           END-IF.
       PASS-ON.
           MOVE WORD-HEARD TO WORD-DONE.
       FAR-WORK.
           IF SLIP-WEIGHT > 500
               ADD 9 TO STEPS
           END-IF.
           IF SLIP-WEIGHT = 77
               ADD 7 TO STEPS
           END-IF.
           IF WORD-DONE = "NONE"
               ADD 5 TO STEPS
           END-IF.
