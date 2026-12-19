       IDENTIFICATION DIVISION.
       PROGRAM-ID. LATERMANY.
      * LATEREND.cbl with sixty steps before the last: the deck needs
      * sixty cards before one is read in the loop.  For the tests of
      * direct.py: a later end that takes many records, more than one
      * run that does not end has the time for; the next such run goes
      * on with it where the time was up.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT DECK-FILE ASSIGN TO 'DECK'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS DECK-ST.
           SELECT WORK-FILE ASSIGN TO 'WORK'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS WORK-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  DECK-FILE.
       01  CARD.
           05 CARD-ORDER       PIC X(4).
           05 CARD-AMOUNT      PIC 9(4).
       FD  WORK-FILE.
       01  WORK-REC.
           05 WORK-KIND        PIC X(3).
           05 WORK-PAGES       PIC 9(3).
       WORKING-STORAGE SECTION.
       01  DECK-ST             PIC XX.
       01  WORK-ST             PIC XX.
       01  DECK-AT-END         PIC X VALUE 'N'.
       01  THE-ORDER           PIC X(4) VALUE SPACES.
       01  THE-AMOUNT          PIC 9(4) VALUE 0.
       01  STEP-NO             PIC 99 VALUE 0.
       01  TOTAL               PIC 9(6) VALUE 0.
       01  CARDS-TAKEN         PIC 9(4) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT DECK-FILE WORK-FILE
           PERFORM A-STEP 60 TIMES
           READ WORK-FILE
              AT END MOVE SPACES TO WORK-REC
           END-READ
           IF WORK-KIND = 'RUN' AND WORK-PAGES > 10
              PERFORM TAKE-CARDS
              IF TOTAL > 500
                 DISPLAY 'A LARGE TOTAL'
              ELSE
                 DISPLAY 'A SMALL TOTAL'
              END-IF
              IF CARDS-TAKEN > 2
                 DISPLAY 'MORE THAN TWO CARDS'
              END-IF
           END-IF
           PERFORM THE-END.
       A-STEP.
           ADD 1 TO STEP-NO
           PERFORM NEXT-CARD
           IF THE-ORDER = 'SKIP'
              DISPLAY 'STEP ' STEP-NO ' LEFT OUT'
           ELSE
              IF THE-ORDER NOT = 'GO'
                 DISPLAY 'STEP ' STEP-NO ': NO SUCH ORDER'
                 PERFORM THE-END
              END-IF
           END-IF.
       TAKE-CARDS.
           PERFORM UNTIL THE-ORDER = 'STOP'
              PERFORM NEXT-CARD
              DISPLAY 'CARD ' THE-ORDER
              IF THE-ORDER = 'ADD'
                 ADD THE-AMOUNT TO TOTAL
                 ADD 1 TO CARDS-TAKEN
              END-IF
           END-PERFORM.
       NEXT-CARD.
           IF DECK-AT-END = 'Y'
              MOVE 'GO' TO THE-ORDER
           ELSE
              READ DECK-FILE
                 AT END
                    MOVE 'Y' TO DECK-AT-END
                    MOVE 'GO' TO THE-ORDER
                 NOT AT END
                    MOVE CARD-ORDER TO THE-ORDER
                    MOVE CARD-AMOUNT TO THE-AMOUNT
              END-READ
           END-IF.
       THE-END.
           CLOSE DECK-FILE WORK-FILE
           STOP RUN.
