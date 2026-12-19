       IDENTIFICATION DIVISION.
       PROGRAM-ID. FINDCARD.
      * A job of many steps.  For each step it looks in a deck for the
      * card of that step: it reads cards until one bears the name it
      * wants.  When the deck is at its end no card is found, and the job
      * waits for one for ever.  For the tests of "answers" rules and of
      * direct.py: what a READ gives has in the card's name what the
      * program wants then, so every step finds its card; what the cards
      * say besides is then looked for as for any other input.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT DECK-FILE ASSIGN TO 'DECK'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS DECK-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  DECK-FILE.
       01  DECK-RECORD         PIC X(20).
       WORKING-STORAGE SECTION.
       01  CARD.
           05 CARD-NAME        PIC X(8).
           05 CARD-CODE        PIC XX.
           05 CARD-AMOUNT      PIC 9(4).
           05 FILLER           PIC X(6).
       01  DECK-ST             PIC XX VALUE '00'.
       01  WANTED-NAME         PIC X(8).
       01  FOUND               PIC X.
       01  MORE                PIC X VALUE 'Y'.
       01  STEP-NO             PIC 9(3) VALUE 0.
       01  STEP-NAME.
           05 FILLER           PIC X(4) VALUE 'STEP'.
           05 STEP-DIGITS      PIC 9(3).
           05 FILLER           PIC X VALUE SPACE.
       01  TOTAL               PIC 9(7) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT DECK-FILE
           MOVE 'START' TO WANTED-NAME
           PERFORM FIND-CARD
           IF CARD-CODE NOT = 'GO'
              DISPLAY 'NOT STARTED'
              PERFORM THE-END
           END-IF
           PERFORM A-STEP UNTIL MORE = 'N'
           MOVE 'FINISH' TO WANTED-NAME
           PERFORM FIND-CARD
           IF TOTAL > 5000
              DISPLAY 'A LARGE TOTAL'
           ELSE
              DISPLAY 'A SMALL TOTAL'
           END-IF
           IF CARD-CODE = 'RP'
              DISPLAY 'A REPORT OF ' STEP-NO ' STEPS'
           END-IF
           PERFORM THE-END.
       A-STEP.
           ADD 1 TO STEP-NO
           MOVE STEP-NO TO STEP-DIGITS
           MOVE STEP-NAME TO WANTED-NAME
           PERFORM FIND-CARD
           EVALUATE CARD-CODE
              WHEN 'AD'
                 ADD CARD-AMOUNT TO TOTAL
              WHEN 'SB'
                 IF CARD-AMOUNT > TOTAL
                    DISPLAY 'STEP ' STEP-NO ': TOO MUCH'
                 ELSE
                    SUBTRACT CARD-AMOUNT FROM TOTAL
                 END-IF
              WHEN 'EN'
                 MOVE 'N' TO MORE
              WHEN OTHER
                 DISPLAY 'STEP ' STEP-NO ' LEFT OUT'
           END-EVALUATE.
       FIND-CARD.
           MOVE 'N' TO FOUND
           PERFORM UNTIL FOUND = 'Y'
              IF DECK-ST = '00'
                 READ DECK-FILE INTO CARD
                 END-READ
              END-IF
              IF DECK-ST = '00' AND CARD-NAME = WANTED-NAME
                 MOVE 'Y' TO FOUND
              END-IF
           END-PERFORM.
       THE-END.
           CLOSE DECK-FILE
           STOP RUN.
