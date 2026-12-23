       IDENTIFICATION DIVISION.
       PROGRAM-ID. LENDSTAL.
      * A lending desk.  It opens its sixty drawers, asking the card
      * file for each, and then for each of forty loans asks three
      * things in turn (the reader, the book, the shelf), each time
      * by seeking the next card that bears the name of
      * what is asked; cards that bear another name are passed over.
      * A card found may be followed by note cards, which are taken
      * with it; the first card that is no note is held for the next
      * seek.  When the cards are at their end nothing is found any
      * more, the file is not read again, and every answer is the
      * usual one.  The asking (ASK-*, SEEK-CARD, NEXT-CARD and
      * TAKE-NOTES) is the desk's routine; what is done with the
      * answers is in ONE-LOAN.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARD-FILE ASSIGN TO 'CARDS'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CARD-FILE.
       01  CARD-LINE           PIC X(80).
       WORKING-STORAGE SECTION.
       01  CARD-ST             PIC XX.
       01  CARD.
           05 CARD-KEY         PIC X(30).
           05 CARD-TEXT        PIC X(32).
           05 CARD-NUM         PIC S9(18).
       01  HELD-CARD           PIC X(80).
       01  HELD-FLAG           PIC X VALUE 'N'.
       01  END-FLAG            PIC X VALUE 'N'.
       01  FOUND-FLAG          PIC X VALUE 'N'.
       01  WANT-KEY            PIC X(30).
       01  SEEK-CTR            PIC 9(4) VALUE 0.
       01  SEEK-PASS           PIC 9 VALUE 0.
       01  LOAN                PIC 9(3) VALUE 0.
       01  DRAWER-STATE        PIC XX VALUE '00'.
       01  READER-STATE        PIC XX VALUE '00'.
       01  READER-AGE          PIC 9(3) VALUE 0.
       01  BOOK-STATE          PIC XX VALUE '00'.
       01  BOOK-KIND           PIC X VALUE SPACE.
       01  SHELF-STATE         PIC XX VALUE '00'.
       01  LATE-LOANS          PIC 9(3) VALUE 0.
       01  RARE-LOANS          PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARD-FILE
           PERFORM ASK-DRAWER 60 TIMES
           PERFORM ONE-LOAN VARYING LOAN FROM 1 BY 1 UNTIL LOAN > 40
           IF LATE-LOANS > 0 AND RARE-LOANS > 0
              DISPLAY 'LATE READERS AND RARE BOOKS'
           END-IF
           CLOSE CARD-FILE
           STOP RUN.
       ONE-LOAN.
           PERFORM ASK-READER
           PERFORM ASK-BOOK
           PERFORM ASK-SHELF
           IF END-FLAG = 'Y'
              IF LOAN > 100
                 DISPLAY 'TOO MANY LOANS'
              END-IF
              IF LATE-LOANS > 50
                 DISPLAY 'TOO MANY LATE'
              END-IF
              IF RARE-LOANS > 50
                 DISPLAY 'TOO MANY RARE'
              END-IF
              IF LOAN = 0
                 DISPLAY 'NO LOAN'
              END-IF
              IF READER-AGE > 150
                 DISPLAY 'AN OLD READER'
              END-IF
           END-IF
           IF READER-STATE = '23'
              ADD 1 TO LATE-LOANS
           END-IF
           IF BOOK-KIND = 'R'
              ADD 1 TO RARE-LOANS
           END-IF
           IF LOAN = 12
              IF READER-AGE > 65
                 DISPLAY 'A LONGER LOAN FOR THE TWELFTH'
              ELSE
                 DISPLAY 'THE TWELFTH AS USUAL'
              END-IF
           END-IF
           IF LOAN = 25
              IF BOOK-STATE = '35'
                 DISPLAY 'THE BOOK OF THE 25TH IS OUT'
              END-IF
              IF SHELF-STATE NOT = '00'
                 DISPLAY 'ITS SHELF IS CLOSED'
              END-IF
           END-IF
           IF LOAN = 38
              EVALUATE BOOK-KIND
                 WHEN 'R'
                    DISPLAY 'A RARE BOOK NEAR THE END'
                 WHEN 'M'
                    DISPLAY 'A MAP NEAR THE END'
                 WHEN OTHER
                    CONTINUE
              END-EVALUATE
           END-IF.
       ASK-DRAWER.
           MOVE 'ASK:DRAWER' TO WANT-KEY
           PERFORM SEEK-CARD
           IF END-FLAG = 'Y'
              MOVE '00' TO CARD-TEXT
              MOVE 0 TO CARD-NUM
           END-IF
           MOVE CARD-TEXT TO DRAWER-STATE
           PERFORM TAKE-NOTES
           IF END-FLAG NOT = 'Y'
              MOVE CARD TO HELD-CARD
              MOVE 'Y' TO HELD-FLAG
           END-IF.
       ASK-READER.
           MOVE 'ASK:READER' TO WANT-KEY
           PERFORM SEEK-CARD
           IF END-FLAG = 'Y'
              MOVE '00' TO CARD-TEXT
              MOVE 0 TO CARD-NUM
           END-IF
           MOVE 'Y' TO FOUND-FLAG
           IF CARD-KEY NOT = 'ASK:READER'
              MOVE 'N' TO FOUND-FLAG
              MOVE '00' TO CARD-TEXT
           END-IF
           MOVE CARD-TEXT TO READER-STATE
           PERFORM TAKE-NOTES
           IF END-FLAG NOT = 'Y'
              MOVE CARD TO HELD-CARD
              MOVE 'Y' TO HELD-FLAG
           END-IF.
       ASK-BOOK.
           MOVE 'ASK:BOOK' TO WANT-KEY
           PERFORM SEEK-CARD
           IF END-FLAG = 'Y'
              MOVE '00' TO CARD-TEXT
              MOVE 0 TO CARD-NUM
           END-IF
           MOVE 'Y' TO FOUND-FLAG
           IF CARD-KEY NOT = 'ASK:BOOK'
              MOVE 'N' TO FOUND-FLAG
              MOVE '00' TO CARD-TEXT
           END-IF
           MOVE CARD-TEXT TO BOOK-STATE
           PERFORM TAKE-NOTES
           IF END-FLAG NOT = 'Y'
              MOVE CARD TO HELD-CARD
              MOVE 'Y' TO HELD-FLAG
           END-IF.
       ASK-SHELF.
           MOVE 'ASK:SHELF' TO WANT-KEY
           PERFORM SEEK-CARD
           IF END-FLAG = 'Y'
              MOVE '00' TO CARD-TEXT
              MOVE 0 TO CARD-NUM
           END-IF
           MOVE 'Y' TO FOUND-FLAG
           IF CARD-KEY NOT = 'ASK:SHELF'
              MOVE 'N' TO FOUND-FLAG
              MOVE '00' TO CARD-TEXT
           END-IF
           MOVE CARD-TEXT TO SHELF-STATE
           PERFORM TAKE-NOTES
           IF END-FLAG NOT = 'Y'
              MOVE CARD TO HELD-CARD
              MOVE 'Y' TO HELD-FLAG
           END-IF.
       NEXT-CARD.
           IF HELD-FLAG = 'Y'
              MOVE HELD-CARD TO CARD
              MOVE 'N' TO HELD-FLAG
              MOVE 'N' TO END-FLAG
           ELSE
              IF CARD-ST = '10'
                 MOVE 'Y' TO END-FLAG
                 EXIT PARAGRAPH
              END-IF
              MOVE 'N' TO END-FLAG
              READ CARD-FILE INTO CARD
                 AT END
                    MOVE 'Y' TO END-FLAG
                    MOVE SPACES TO CARD-KEY
                    MOVE SPACES TO CARD-TEXT
                    MOVE 0 TO CARD-NUM
              END-READ
           END-IF.
       SEEK-CARD.
           MOVE 0 TO SEEK-CTR
           MOVE 0 TO SEEK-PASS
           MOVE SPACES TO CARD-KEY
           PERFORM UNTIL CARD-KEY = WANT-KEY
                   OR SEEK-CTR >= 9999
                   OR SEEK-PASS >= 2
              PERFORM NEXT-CARD
              IF CARD-ST NOT = '00'
                 MOVE 'Y' TO END-FLAG
              END-IF
              IF END-FLAG = 'Y'
                 MOVE 2 TO SEEK-PASS
              ELSE
                 ADD 1 TO SEEK-CTR
              END-IF
           END-PERFORM.
       TAKE-NOTES.
           PERFORM NEXT-CARD
           IF END-FLAG = 'N'
              IF CARD-KEY(1:5) = 'NOTE:'
                 EVALUATE CARD-KEY(6:25)
                    WHEN 'READER-AGE'
                       MOVE CARD-NUM TO READER-AGE
                    WHEN 'BOOK-KIND'
                       MOVE CARD-TEXT(1:1) TO BOOK-KIND
                    WHEN OTHER
                       CONTINUE
                 END-EVALUATE
                 GO TO TAKE-NOTES
              END-IF
           END-IF.
