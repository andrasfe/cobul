       IDENTIFICATION DIVISION.
       PROGRAM-ID. ERRDESK.
      *> A lending desk: every step reports what goes wrong to one
      *> routine with a level, which ends the program when the level is
      *> high and comes back otherwise.  What comes after a step is
      *> reached when nothing went wrong, or nothing that bad.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT DESK-FILE ASSIGN TO "DESK"
               FILE STATUS IS DESK-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  DESK-FILE.
       01  DESK-REC.
           05  DESK-KIND           PIC X(02).
           05  DESK-NAME           PIC X(08).
           05  DESK-DAYS           PIC 9(03).
           05  DESK-CLASS          PIC X(01).
       WORKING-STORAGE SECTION.
       01  DESK-ST                 PIC XX.
       01  ERR-LEVEL               PIC 9(02) VALUE 0.
       01  MSG-TEXT                PIC X(20).
       01  OPEN-DAY                PIC X(08).
       01  AT-END-SW               PIC X VALUE 'N'.
       01  N-WARN                  PIC 9(04) VALUE 0.
       01  N-NOTE                  PIC 9(04) VALUE 0.
       01  N-LENT                  PIC 9(04) VALUE 0.
       01  N-BACK                  PIC 9(04) VALUE 0.
       01  N-LATE                  PIC 9(04) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-LINE.
           PERFORM 1000-START THRU 1000-EXIT.
           PERFORM 2000-CARD THRU 2000-EXIT UNTIL AT-END-SW = 'Y'.
           PERFORM 3000-CLOSE THRU 3000-EXIT.
           STOP RUN.
       1000-START.
           OPEN INPUT DESK-FILE.
           IF DESK-ST NOT = '00'
               MOVE 'NO DESK' TO MSG-TEXT
               MOVE 12 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT.
           PERFORM 1500-READ THRU 1500-EXIT.
           IF AT-END-SW = 'Y'
               MOVE 'NO FIRST CARD' TO MSG-TEXT
               MOVE 12 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT.
           IF DESK-KIND NOT = 'HD'
               MOVE 'NOT A HEADER' TO MSG-TEXT
               MOVE 12 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT.
           IF DESK-NAME NOT = 'LENDDESK'
               MOVE 'NOT OUR HEADER' TO MSG-TEXT
               MOVE 12 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT.
           IF DESK-DAYS = ZERO
               MOVE 'NO DAY' TO MSG-TEXT
               MOVE 4 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT.
           PERFORM 1500-READ THRU 1500-EXIT.
       1000-EXIT.
           EXIT.
       1500-READ.
           READ DESK-FILE
               AT END MOVE 'Y' TO AT-END-SW.
           IF DESK-ST NOT = '00' AND DESK-ST NOT = '10'
               MOVE 'READ' TO MSG-TEXT
               MOVE 12 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT.
       1500-EXIT.
           EXIT.
       2000-CARD.
           EVALUATE DESK-KIND
               WHEN 'LN'
                   PERFORM 2100-LEND THRU 2100-EXIT
               WHEN 'BK'
                   PERFORM 2200-BACK THRU 2200-EXIT
               WHEN OTHER
                   MOVE 'WHAT IS THIS' TO MSG-TEXT
                   MOVE 0 TO ERR-LEVEL
                   PERFORM 8000-ERROR THRU 8000-EXIT
           END-EVALUATE.
           PERFORM 1500-READ THRU 1500-EXIT.
       2000-EXIT.
           EXIT.
       2100-LEND.
           IF DESK-NAME = SPACES
               MOVE 'TO WHOM' TO MSG-TEXT
               MOVE 4 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT
               GO TO 2100-EXIT.
           IF DESK-DAYS > 28
               MOVE 'TOO LONG' TO MSG-TEXT
               MOVE 2 TO ERR-LEVEL
               PERFORM 8000-ERROR THRU 8000-EXIT
               MOVE 28 TO DESK-DAYS.
           ADD 1 TO N-LENT.
           IF DESK-CLASS = 'R'
               ADD 1 TO N-NOTE.
       2100-EXIT.
           EXIT.
       2200-BACK.
           IF DESK-DAYS > 28
               ADD 1 TO N-LATE
               IF DESK-CLASS = 'R'
                   MOVE 'RARE AND LATE' TO MSG-TEXT
                   MOVE 4 TO ERR-LEVEL
                   PERFORM 8000-ERROR THRU 8000-EXIT.
           ADD 1 TO N-BACK.
       2200-EXIT.
           EXIT.
       3000-CLOSE.
           CLOSE DESK-FILE.
           IF N-LENT > N-BACK
               DISPLAY 'STILL OUT'.
           IF N-WARN > 2
               DISPLAY 'MANY WARNINGS'.
       3000-EXIT.
           EXIT.
       8000-ERROR.
           DISPLAY MSG-TEXT.
           EVALUATE TRUE
               WHEN ERR-LEVEL > 8
                   CLOSE DESK-FILE
                   MOVE ERR-LEVEL TO RETURN-CODE
                   STOP RUN
               WHEN ERR-LEVEL > 2
                   ADD 1 TO N-WARN
               WHEN OTHER
                   ADD 1 TO N-NOTE
           END-EVALUATE.
       8000-EXIT.
           EXIT.
