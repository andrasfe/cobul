       IDENTIFICATION DIVISION.
       PROGRAM-ID. FERRIES.
      *> A ferry takes its orders from a pile of slips.  Whoever wants
      *> one looks through the pile for a slip with their name on it,
      *> and lays aside those before it; when the pile is used up they
      *> are told nothing.  The boat is checked over and over until a
      *> slip says that nothing is left to check, and only then people
      *> go on board, until a slip says that all are there.  A pile that
      *> ends the checks and has nothing after that leaves the ferry at
      *> the quay for good: the run does not end, and what it took is
      *> had by a run that ends only if more slips are laid under it.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT SLIPS ASSIGN TO 'SLIPS'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS PILE-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD SLIPS.
       01 SLIP.
          05 SLIP-NAME        PIC X(12).
          05 SLIP-SAYS        PIC X(4).
          05 SLIP-COUNT       PIC 9(3).
       WORKING-STORAGE SECTION.
       01 PILE-STATUS         PIC XX VALUE SPACES.
       01 PILE-USED           PIC X VALUE 'N'.
       01 WANTED              PIC X(12) VALUE SPACES.
       01 TOLD                PIC X(4) VALUE SPACES.
       01 COUNTED             PIC 9(3) VALUE 0.
       01 CHECKED             PIC X VALUE 'N'.
       01 ALL-THERE           PIC X VALUE 'N'.
       01 CHECKS              PIC 9(4) VALUE 0.
       01 ABOARD              PIC 9(6) VALUE 0.
       PROCEDURE DIVISION.
       SAIL.
           OPEN INPUT SLIPS
           MOVE 'HARBOUR' TO WANTED
           PERFORM LOOK-FOR
           IF TOLD = 'SHUT'
             PERFORM STAY
           END-IF
           PERFORM CHECK-BOAT UNTIL CHECKED = 'Y'
           MOVE 'CAPTAIN' TO WANTED
           PERFORM LOOK-FOR
           IF TOLD = 'SICK'
             PERFORM STAY
           END-IF
           PERFORM GO-ABOARD UNTIL ALL-THERE = 'Y'
           IF ABOARD > 900
             DISPLAY 'TOO MANY'
           ELSE
             DISPLAY 'AWAY'
           END-IF
           IF CHECKS = 2
             DISPLAY 'CHECKED TWICE'
           END-IF
           CLOSE SLIPS
           STOP RUN.
       CHECK-BOAT.
           MOVE 'BOAT' TO WANTED
           PERFORM LOOK-FOR
           EVALUATE TOLD
             WHEN 'GOOD'
               ADD 1 TO CHECKS
             WHEN 'NONE'
               MOVE 'Y' TO CHECKED
             WHEN OTHER
               PERFORM STAY
           END-EVALUATE.
       GO-ABOARD.
           MOVE 'QUAY' TO WANTED
           PERFORM LOOK-FOR
           IF TOLD = 'LAST'
             MOVE 'Y' TO ALL-THERE
           ELSE
             ADD COUNTED TO ABOARD
           END-IF.
       STAY.
           DISPLAY 'NOT TODAY'
           CLOSE SLIPS
           STOP RUN.
       LOOK-FOR.
           MOVE SPACES TO TOLD
           MOVE 0 TO COUNTED
           PERFORM TAKE-SLIP
           PERFORM TAKE-SLIP
             UNTIL SLIP-NAME = WANTED OR PILE-USED = 'Y'
           IF PILE-USED = 'N'
             MOVE SLIP-SAYS TO TOLD
             MOVE SLIP-COUNT TO COUNTED
           END-IF.
       TAKE-SLIP.
           IF PILE-USED = 'N'
             READ SLIPS
               AT END
                 MOVE 'Y' TO PILE-USED
             END-READ
           END-IF.
