       IDENTIFICATION DIVISION.
       PROGRAM-ID. TURNS.
      *> A switch made of a jump: the first card opens the shop, the
      *> ones after it are sold, returned or counted by what the card
      *> before has set the jump to.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 W-CARD.
          05 W-KIND       PIC X(4).
          05 W-NUMBER     PIC 9(4).
       01 W-SUM           PIC 9(6) VALUE 0.
       01 W-CARDS         PIC 9(2) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-LINE.
           PERFORM ONE-CARD THRU ONE-CARD-END 6 TIMES.
           IF W-SUM = 4711
              DISPLAY 'EXACT'
           END-IF.
           STOP RUN.
       ONE-CARD.
           ACCEPT W-CARD.
           ADD 1 TO W-CARDS.
       BY-TURN.
           GO TO OPENING.
       OPENING.
           IF W-KIND = 'OPEN'
              ALTER BY-TURN TO PROCEED TO SELLING
           ELSE
              DISPLAY 'CLOSED'
           END-IF.
           GO TO ONE-CARD-END.
       SELLING.
           IF W-KIND = 'BACK'
              ALTER BY-TURN TO PROCEED TO TAKING
              GO TO ONE-CARD-END
           END-IF.
           ADD W-NUMBER TO W-SUM.
           GO TO ONE-CARD-END.
       TAKING.
           IF W-KIND = 'SELL'
              ALTER BY-TURN TO PROCEED TO SELLING
              GO TO ONE-CARD-END
           END-IF.
           IF W-NUMBER = 1234
              DISPLAY 'RETURNED'
           END-IF.
       ONE-CARD-END.
           EXIT.
