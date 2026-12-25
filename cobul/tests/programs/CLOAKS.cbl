      *> A cloakroom: cards say what is known of the coat that is handed
      *> in, item by item and by name, and which coat is the last.  Each
      *> coat is put on the next hook as it was when its cards were
      *> read; what is on the hooks is looked at after the last one,
      *> when the coat itself has been cleared once more.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. CLOAKS.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARDS ASSIGN TO 'CARDS'
             ORGANIZATION IS LINE SEQUENTIAL FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD CARDS.
       01 CARD.
           05 CARD-KIND PIC X(4).
           05 CARD-NAME PIC X(10).
           05 CARD-TEXT PIC X(20).
       WORKING-STORAGE SECTION.
       01 CARD-ST PIC XX.
       01 LAST-COAT PIC X VALUE 'N'.
       01 HOOK-NO PIC 9(4) VALUE 0.
       01 ODD-ONES PIC 9(4) VALUE 0.
       01 COAT.
           05 COAT-SIZE PIC X(2).
           05 COAT-COLOUR PIC X(8).
           05 COAT-OWNER PIC X(12).
           05 COAT-LINING PIC X(8).
       01 SHELF.
           05 SHELF-SIZE PIC X(2).
           05 SHELF-COLOUR PIC X(8).
           05 FILLER PIC X(20).
       01 HOOKS.
           05 HOOK OCCURS 12 TIMES.
             10 HOOK-COAT PIC X(30) VALUE SPACES.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARDS
           PERFORM TAKE-CARD
           PERFORM TAKE-COAT UNTIL LAST-COAT = 'Y'
           CLOSE CARDS
           IF SHELF-SIZE NOT < '42' AND SHELF-SIZE NOT > '56'
             PERFORM LOOK-AT-SHELF
           END-IF
           IF HOOK-COAT(1)(11:3) = 'MRS'
             PERFORM LOOK-AT-HOOK
           END-IF
           DISPLAY 'ODD ONES ' ODD-ONES
           GOBACK.
       TAKE-COAT.
           INITIALIZE COAT
           PERFORM TELL-COAT UNTIL CARD-KIND NOT = 'SAY '
           IF CARD-KIND = 'LAST' OR CARD-ST NOT = '00'
             MOVE 'Y' TO LAST-COAT
           ELSE
             PERFORM HANG-UP
             PERFORM TAKE-CARD
           END-IF.
       HANG-UP.
           IF HOOK-NO < 12
             ADD 1 TO HOOK-NO
             MOVE COAT TO HOOK(HOOK-NO)
           END-IF
           MOVE COAT TO SHELF.
       TELL-COAT.
           EVALUATE CARD-NAME
             WHEN 'SIZE'   MOVE CARD-TEXT TO COAT-SIZE
             WHEN 'COLOUR' MOVE CARD-TEXT TO COAT-COLOUR
             WHEN 'OWNER'  MOVE CARD-TEXT TO COAT-OWNER
             WHEN 'LINING' MOVE CARD-TEXT TO COAT-LINING
             WHEN OTHER    ADD 1 TO ODD-ONES
           END-EVALUATE
           PERFORM TAKE-CARD.
       TAKE-CARD.
           MOVE SPACES TO CARD
           READ CARDS
             AT END MOVE SPACES TO CARD
           END-READ.
       LOOK-AT-SHELF.
           IF SHELF-COLOUR = 'SCARLET'
             DISPLAY 'BY THE DOOR'
           END-IF
           IF SHELF-COLOUR = 'BLACK'
             DISPLAY 'ONE OF MANY'
           END-IF.
       LOOK-AT-HOOK.
           IF HOOK-COAT(1)(23:4) = 'SILK'
             DISPLAY 'WITH CARE'
           END-IF
           IF HOOK-COAT(1)(3:5) = 'WHITE'
             DISPLAY 'AND DRY'
           END-IF.
