       IDENTIFICATION DIVISION.
       PROGRAM-ID. TOLLGATE.
      *> A toll gate is opened in the morning.  What the keeper is told
      *> is on the lines of one ledger: the weather, the state of the
      *> road, then who comes.  A ledger that is at its end says nothing
      *> more, and is not looked into again; for the weather and the road
      *> that is as good as fine.  The keeper has to be in the book of
      *> those allowed to open the gate, or not in any book.  Then carts
      *> are let in until a line says that the gate is to be shut.  So a
      *> run with an empty ledger gets as far as the gate, and once the
      *> gate is open it stays so for good: only one that was given its
      *> lines from the first on comes to the evening.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT LEDGER ASSIGN TO 'LEDGER'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS LEDGER-STATUS.
           SELECT KEEPERS ASSIGN TO 'KEEPERS'
               ORGANIZATION IS INDEXED
               ACCESS MODE IS RANDOM
               RECORD KEY IS KEEPER-NAME
               FILE STATUS IS BOOK-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD LEDGER.
       01 LEDGER-LINE.
          05 LINE-ABOUT       PIC X(8).
          05 LINE-SAYS        PIC X(6).
       FD KEEPERS.
       01 KEEPER.
          05 KEEPER-NAME      PIC X(8).
          05 KEEPER-MAY       PIC X(3).
       WORKING-STORAGE SECTION.
       01 LEDGER-STATUS       PIC XX VALUE SPACES.
       01 BOOK-STATUS         PIC XX VALUE SPACES.
       01 LEDGER-DONE         PIC X VALUE 'N'.
       01 TOLD                PIC X(6) VALUE SPACES.
       01 GATE-SHUT           PIC X VALUE 'N'.
       01 CARTS               PIC 9(4) VALUE 0.
       01 RIDERS              PIC 9(4) VALUE 0.
       PROCEDURE DIVISION.
       MORNING.
           OPEN INPUT LEDGER
           PERFORM NEXT-LINE
           IF TOLD = 'STORM'
             PERFORM NOT-TODAY
           END-IF
           PERFORM NEXT-LINE
           IF TOLD = 'FLOOD' OR TOLD = 'SNOW'
             PERFORM NOT-TODAY
           END-IF
           OPEN INPUT KEEPERS
           MOVE 'WARDEN' TO KEEPER-NAME
           READ KEEPERS
             INVALID KEY
               DISPLAY 'NOBODY KNOWS THE KEEPER'
             NOT INVALID KEY
               IF KEEPER-MAY NOT = 'YES'
                 PERFORM NOT-TODAY
               END-IF
           END-READ
           PERFORM LET-IN UNTIL GATE-SHUT = 'Y'
           IF CARTS > 1
             DISPLAY 'A GOOD DAY'
           END-IF
           IF RIDERS = 1
             DISPLAY 'ONE RIDER'
           ELSE
             DISPLAY 'NOT ONE RIDER'
           END-IF
           CLOSE LEDGER
           STOP RUN.
       LET-IN.
           PERFORM NEXT-LINE
           EVALUATE TOLD
             WHEN 'CART'
               ADD 1 TO CARTS
             WHEN 'RIDER'
               ADD 1 TO RIDERS
             WHEN 'SHUT'
               MOVE 'Y' TO GATE-SHUT
             WHEN OTHER
               CONTINUE
           END-EVALUATE.
       NOT-TODAY.
           DISPLAY 'NOT TODAY'
           CLOSE LEDGER
           STOP RUN.
       NEXT-LINE.
           MOVE SPACES TO TOLD
           IF LEDGER-DONE = 'N'
             READ LEDGER
               AT END
                 MOVE 'Y' TO LEDGER-DONE
               NOT AT END
                 MOVE LINE-SAYS TO TOLD
             END-READ
           END-IF.
