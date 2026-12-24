      *> A paper of eight questions, answered in any order, one answer to
      *> a card; TAKE-ANSWERS takes cards until one is not an answer.
      *> Then each answer is looked at by itself, for three replies: a
      *> run can show one of them for every question at once, and to
      *> make them all by a run each is eight times the work.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. SURVEY.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARD-FILE ASSIGN TO "CARDS"
               ORGANIZATION LINE SEQUENTIAL
               FILE STATUS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CARD-FILE.
       01  CARD.
           05  CARD-KIND           PIC X(4).
           05  CARD-NAME           PIC X(3).
           05  CARD-REPLY          PIC X(2).
       WORKING-STORAGE SECTION.
       01  CARD-ST                 PIC XX VALUE '00'.
       01  MORE-CARDS              PIC X VALUE 'Y'.
       01  MY-SUM                  PIC 9(4) VALUE 0.
       01  REPLIES.
           05  R-AGE               PIC X(2).
           05  R-BED               PIC X(2).
           05  R-CAR               PIC X(2).
           05  R-DOG               PIC X(2).
           05  R-EGG               PIC X(2).
           05  R-FAN               PIC X(2).
           05  R-GAS               PIC X(2).
           05  R-HAT               PIC X(2).
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARD-FILE
           MOVE SPACES TO REPLIES
           PERFORM TAKE-ANSWERS
           IF R-AGE = 'K7'
              ADD 1 TO MY-SUM
           END-IF
           IF R-AGE = 'M2'
              ADD 2 TO MY-SUM
           END-IF
           IF R-AGE = 'R9'
              ADD 3 TO MY-SUM
           END-IF
           IF R-BED = 'K7'
              ADD 4 TO MY-SUM
           END-IF
           IF R-BED = 'M2'
              ADD 5 TO MY-SUM
           END-IF
           IF R-BED = 'R9'
              ADD 6 TO MY-SUM
           END-IF
           IF R-CAR = 'K7'
              ADD 7 TO MY-SUM
           END-IF
           IF R-CAR = 'M2'
              ADD 8 TO MY-SUM
           END-IF
           IF R-CAR = 'R9'
              ADD 9 TO MY-SUM
           END-IF
           IF R-DOG = 'K7'
              ADD 10 TO MY-SUM
           END-IF
           IF R-DOG = 'M2'
              ADD 11 TO MY-SUM
           END-IF
           IF R-DOG = 'R9'
              ADD 12 TO MY-SUM
           END-IF
           IF R-EGG = 'K7'
              ADD 13 TO MY-SUM
           END-IF
           IF R-EGG = 'M2'
              ADD 14 TO MY-SUM
           END-IF
           IF R-EGG = 'R9'
              ADD 15 TO MY-SUM
           END-IF
           IF R-FAN = 'K7'
              ADD 16 TO MY-SUM
           END-IF
           IF R-FAN = 'M2'
              ADD 17 TO MY-SUM
           END-IF
           IF R-FAN = 'R9'
              ADD 18 TO MY-SUM
           END-IF
           IF R-GAS = 'K7'
              ADD 19 TO MY-SUM
           END-IF
           IF R-GAS = 'M2'
              ADD 20 TO MY-SUM
           END-IF
           IF R-GAS = 'R9'
              ADD 21 TO MY-SUM
           END-IF
           IF R-HAT = 'K7'
              ADD 22 TO MY-SUM
           END-IF
           IF R-HAT = 'M2'
              ADD 23 TO MY-SUM
           END-IF
           IF R-HAT = 'R9'
              ADD 24 TO MY-SUM
           END-IF
           DISPLAY MY-SUM
           CLOSE CARD-FILE
           STOP RUN.
       TAKE-ANSWERS.
           MOVE 'Y' TO MORE-CARDS
           PERFORM UNTIL MORE-CARDS = 'N'
              READ CARD-FILE
                 AT END MOVE SPACES TO CARD
              END-READ
              IF CARD-KIND = 'ANS:'
                 EVALUATE CARD-NAME
                    WHEN 'AGE' MOVE CARD-REPLY TO R-AGE
                    WHEN 'BED' MOVE CARD-REPLY TO R-BED
                    WHEN 'CAR' MOVE CARD-REPLY TO R-CAR
                    WHEN 'DOG' MOVE CARD-REPLY TO R-DOG
                    WHEN 'EGG' MOVE CARD-REPLY TO R-EGG
                    WHEN 'FAN' MOVE CARD-REPLY TO R-FAN
                    WHEN 'GAS' MOVE CARD-REPLY TO R-GAS
                    WHEN 'HAT' MOVE CARD-REPLY TO R-HAT
                    WHEN OTHER CONTINUE
                 END-EVALUATE
              ELSE
                 MOVE 'N' TO MORE-CARDS
              END-IF
           END-PERFORM.
