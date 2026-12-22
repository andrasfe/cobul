       IDENTIFICATION DIVISION.
       PROGRAM-ID. FERRY.
      * A ferry's crossings for one day.  The boat's own record is read
      * by its number; without it there is no crossing.  With it the
      * tide service is asked again and again for the next slack water
      * until it says that there is none left today: only that answer,
      * and only as the last one of a round, ends the day.  What is
      * done with the crossings comes after that.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT BOAT-FILE ASSIGN TO 'BOATS'
               ORGANIZATION IS INDEXED
               ACCESS MODE IS RANDOM
               RECORD KEY IS BT-NUMBER
               FILE STATUS IS BOAT-ST.
           SELECT CARD-FILE ASSIGN TO 'CARDS'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  BOAT-FILE.
       01  BOAT-REC.
           05 BT-NUMBER        PIC 9(6).
           05 BT-DRAUGHT       PIC 9(3).
           05 BT-KIND          PIC X.
       FD  CARD-FILE.
       01  CARD-REC            PIC X(80).
       WORKING-STORAGE SECTION.
       01  CARD-ST             PIC XX.
       01  CARD.
           05 CARD-KEY         PIC X(30).
           05 CARD-TEXT        PIC X(32).
           05 CARD-NUM         PIC S9(18).
       01  HELD-CARD           PIC X(80).
       01  HELD-FLAG           PIC X VALUE 'N'.
       01  END-FLAG            PIC X VALUE 'N'.
       01  WANT-KEY            PIC X(30).
       01  SEEK-CTR            PIC 9(4).
       01  SEEK-PASS           PIC 9.
       01  FOUND               PIC X.
       01  ENTRIES             PIC 9(3) VALUE 0.
       01  LOG-ST              PIC XX.
       01  BOAT-ST             PIC XX.
       01  MODE-FLAG           PIC X VALUE 'A'.
       01  DAY-OVER            PIC X VALUE 'N'.
       01  CROSSINGS           PIC 9(3) VALUE 0.
       01  DEEP-ONES           PIC 9(3) VALUE 0.
       01  TIDE-ANSWER.
           05 TIDE-ST          PIC XX.
           05 TIDE-DEPTH       PIC 9(3).
           05 TIDE-MORE        PIC X.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARD-FILE
           OPEN INPUT BOAT-FILE
           PERFORM ONE-ENTRY 100 TIMES
           PERFORM FIND-BOAT
           PERFORM THE-BOOKS
           CLOSE BOAT-FILE
           STOP RUN.
       ONE-ENTRY.
           PERFORM ASK-LOG
           IF LOG-ST = 'NO'
              DISPLAY 'AN ENTRY IS MISSING'
           ELSE
              ADD 1 TO ENTRIES
           END-IF.
       FIND-BOAT.
           MOVE 104233 TO BT-NUMBER
           PERFORM ASK-BOAT
           IF BOAT-ST NOT = '00' AND NOT = '02'
              DISPLAY 'NO SUCH BOAT ' BOAT-ST
           ELSE
              PERFORM THE-DAY
              MOVE 'B' TO MODE-FLAG
           END-IF.
       THE-DAY.
           PERFORM UNTIL DAY-OVER = 'Y'
              MOVE 'N' TO DAY-OVER
              MOVE SPACES TO TIDE-ST
              PERFORM ASK-TIDE
              IF TIDE-ST = 'OK'
                 ADD 1 TO CROSSINGS
                 IF TIDE-DEPTH > BT-DRAUGHT
                    ADD 1 TO DEEP-ONES
                 END-IF
              ELSE
                 IF TIDE-ST = 'GB' OR 'GE'
                    IF TIDE-MORE NOT = '1'
                       PERFORM ASK-TIDE
                    END-IF
                 END-IF
              END-IF
              IF TIDE-ST = 'GE'
                 MOVE 'Y' TO DAY-OVER
              END-IF
           END-PERFORM.
       THE-BOOKS.
           IF MODE-FLAG = 'B'
              IF CROSSINGS > 2
                 DISPLAY 'A BUSY DAY'
              ELSE
                 DISPLAY 'A QUIET DAY'
              END-IF
              IF DEEP-ONES = CROSSINGS AND CROSSINGS > 0
                 DISPLAY 'DEEP WATER ALL DAY'
              END-IF
              EVALUATE BT-KIND
                 WHEN 'C'
                    DISPLAY 'CARS'
                 WHEN 'P'
                    DISPLAY 'PASSENGERS ONLY'
                 WHEN OTHER
                    DISPLAY 'FREIGHT'
              END-EVALUATE
           ELSE
              DISPLAY 'NOTHING TO BOOK'
           END-IF.
       ASK-LOG.
           MOVE 'ASK:LOG' TO WANT-KEY
           PERFORM SEEK-CARD
           IF CARD-KEY = WANT-KEY
              MOVE CARD-TEXT(1:2) TO LOG-ST
           ELSE
              MOVE '00' TO LOG-ST
           END-IF.
       ASK-BOAT.
           MOVE 'ASK:BOAT' TO WANT-KEY
           PERFORM SEEK-CARD
           IF CARD-KEY = WANT-KEY
              MOVE CARD-TEXT(1:2) TO BOAT-ST
              MOVE CARD-NUM TO BT-DRAUGHT
           ELSE
              READ BOAT-FILE
                 INVALID KEY CONTINUE
              END-READ
              IF BOAT-ST NOT = '00' AND CARD-ST NOT = '00'
                 MOVE CARD-ST TO BOAT-ST
              END-IF
           END-IF.
       ASK-TIDE.
           MOVE 'ASK:TIDE' TO WANT-KEY
           PERFORM SEEK-CARD
           IF CARD-KEY = WANT-KEY
              MOVE CARD-TEXT(1:2) TO TIDE-ST
              MOVE CARD-NUM TO TIDE-DEPTH
           ELSE
              MOVE '00' TO TIDE-ST
              MOVE 0 TO TIDE-DEPTH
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
