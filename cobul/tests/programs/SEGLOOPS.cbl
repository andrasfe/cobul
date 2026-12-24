       IDENTIFICATION DIVISION.
       PROGRAM-ID. SEGLOOPS.
      *  Two loops, one in the other, that ask for the next thing until
      *  a status says that there is no more.  What a request is
      *  answered with is on cards: one for the request itself, then
      *  one for each item it sets.  Once the cards are used up every
      *  request is answered "fine", and neither loop ends.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARD-FILE ASSIGN TO CARDS
               ORGANIZATION IS SEQUENTIAL
               FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD CARD-FILE.
       01 CARD-RECORD.
          05 CARD-KEY                PIC X(12).
          05 CARD-TEXT               PIC X(8).
          05 CARD-NUM                PIC 9(5).
       WORKING-STORAGE SECTION.
       01 CARD-ST                    PIC XX.
       01 OVER-FLAG                  PIC X VALUE 'N'.
       01 KEPT-FLAG                  PIC X VALUE 'N'.
       01 KEPT-CARD                  PIC X(25).
       01 DB-STATUS                  PIC XX.
       01 HEAD-REC.
          05 HEAD-ID                 PIC X(8).
          05 HEAD-AMT                PIC 9(5).
       01 PART-REC.
          05 PART-ID                 PIC X(8).
          05 PART-QTY                PIC 9(5).
       01 NO-MORE-HEADS              PIC X VALUE SPACE.
       01 NO-MORE-PARTS              PIC X VALUE SPACE.
       01 HEADS                      PIC 9(5) VALUE 0.
       01 PARTS                      PIC 9(5) VALUE 0.
       01 TOTAL-QTY                  PIC 9(7) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-LINE.
           OPEN INPUT CARD-FILE.
           PERFORM NEXT-HEAD UNTIL NO-MORE-HEADS = 'Y'.
           PERFORM WRAP-UP.
           CLOSE CARD-FILE.
           STOP RUN.
       NEXT-HEAD.
           MOVE SPACES TO DB-STATUS.
           PERFORM ASK-DB.
           IF DB-STATUS = SPACES
              ADD 1 TO HEADS
              IF HEAD-ID NOT = SPACES
                 MOVE SPACE TO NO-MORE-PARTS
                 PERFORM NEXT-PART UNTIL NO-MORE-PARTS = 'Y'
              END-IF
           END-IF.
           IF DB-STATUS = 'GB'
              MOVE 'Y' TO NO-MORE-HEADS
           END-IF.
           IF DB-STATUS NOT = SPACES AND NOT = 'GB'
              DISPLAY 'HEAD ' DB-STATUS
              MOVE 'Y' TO NO-MORE-HEADS
           END-IF.
       NEXT-PART.
           PERFORM ASK-DB.
           IF DB-STATUS = SPACES
              ADD 1 TO PARTS
              ADD PART-QTY TO TOTAL-QTY
              IF PART-QTY > 500
                 DISPLAY 'BIG ' PART-ID
              END-IF
           END-IF.
           IF DB-STATUS = 'GE'
              MOVE 'Y' TO NO-MORE-PARTS
              MOVE SPACES TO DB-STATUS
           END-IF.
       WRAP-UP.
           IF PARTS > 3
              DISPLAY 'MANY PARTS'
           END-IF.
           IF TOTAL-QTY = 1234
              DISPLAY 'THE VERY SUM'
           END-IF.
           IF HEADS = 0
              DISPLAY 'NOTHING'
           END-IF.
       ASK-DB.
           PERFORM NEXT-CARD.
           PERFORM SET-ITEMS THRU SET-ITEMS-EXIT.
       SET-ITEMS.
           PERFORM NEXT-CARD.
           IF OVER-FLAG = 'Y'
              GO TO SET-ITEMS-EXIT
           END-IF.
           EVALUATE CARD-KEY
              WHEN 'SET:STATUS'
                 MOVE CARD-TEXT TO DB-STATUS
              WHEN 'SET:HEAD-ID'
                 MOVE CARD-TEXT TO HEAD-ID
              WHEN 'SET:HEAD-AMT'
                 MOVE CARD-NUM TO HEAD-AMT
              WHEN 'SET:PART-ID'
                 MOVE CARD-TEXT TO PART-ID
              WHEN 'SET:PART-QTY'
                 MOVE CARD-NUM TO PART-QTY
              WHEN OTHER
                 MOVE CARD-RECORD TO KEPT-CARD
                 MOVE 'Y' TO KEPT-FLAG
                 GO TO SET-ITEMS-EXIT
           END-EVALUATE.
           GO TO SET-ITEMS.
       SET-ITEMS-EXIT.
           EXIT.
       NEXT-CARD.
           IF KEPT-FLAG = 'Y'
              MOVE KEPT-CARD TO CARD-RECORD
              MOVE 'N' TO KEPT-FLAG
           ELSE
              IF OVER-FLAG = 'N'
                 READ CARD-FILE
                    AT END
                       MOVE 'Y' TO OVER-FLAG
                       MOVE SPACES TO CARD-RECORD
                 END-READ
              END-IF
           END-IF.
