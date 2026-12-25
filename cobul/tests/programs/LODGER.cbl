       IDENTIFICATION DIVISION.
       PROGRAM-ID. LODGER.
      * Every line is read by one routine, whoever wants it; past the
      * last one it gives blank lines and does not read again.  The first
      * lines say who comes, up to a line that says DONE; a lodger with
      * a room then stays, a line a day, until a line says LEAVE.  When
      * the lines are at their end first, the lodger stays for ever.
      * For the tests of direct.py: the run that does not end goes round
      * a loop that asks what the first loop asked too (is this line the
      * last of its kind?).  Answered the other way there, long before,
      * the run ends at once, and nobody has a room any more: that is
      * another run.  The loop it is in has to be ended.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-WORD          PIC X(6).
           05 IN-NUMBER        PIC X(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  LINES-OVER          PIC X VALUE 'N'.
       01  KNOWN               PIC X VALUE 'N'.
       01  GONE                PIC X VALUE 'N'.
       01  ROOM-NO             PIC X(4) VALUE SPACES.
       01  DAYS-HERE           PIC 9(6) VALUE 0.
       01  MEALS               PIC 9(6) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM NEXT-LINE UNTIL KNOWN = 'Y' OR LINES-OVER = 'Y'
           IF ROOM-NO IS NUMERIC
              MOVE 'N' TO GONE
              PERFORM ONE-DAY UNTIL GONE = 'Y'
              IF DAYS-HERE > 1
                 DISPLAY 'STAYED FOR SOME DAYS'
              END-IF
              IF MEALS > 0
                 DISPLAY 'HAD SOMETHING TO EAT'
              END-IF
           ELSE
              DISPLAY 'NO ROOM WAS TAKEN'
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       ONE-DAY.
           PERFORM NEXT-LINE
           ADD 1 TO DAYS-HERE.
       NEXT-LINE.
           IF LINES-OVER = 'N'
              READ IN-FILE
                 AT END MOVE 'Y' TO LINES-OVER
              END-READ
           END-IF
           IF LINES-OVER = 'Y'
              MOVE SPACES TO IN-REC
           END-IF
           IF IN-WORD = 'DONE'
              MOVE 'Y' TO KNOWN
           END-IF
           IF IN-WORD = 'ROOM'
              MOVE IN-NUMBER TO ROOM-NO
           END-IF
           IF IN-WORD = 'MEAL'
              ADD 1 TO MEALS
           END-IF
           IF IN-WORD = 'LEAVE'
              MOVE 'Y' TO GONE
           END-IF.
