      * A bellhop's round: at each floor a card is looked for that bears
      * the floor's name; a note after it may say what is wrong
      * there, and then the round is over.  At last the guests are taken
      * one by one until a note says that there are no more.  With no
      * cards left every answer is blank: nothing is wrong, and nobody
      * says that there are no more guests, so the round never ends.
      * A card END says that there are no cards after it.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. BELLHOP.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARDS ASSIGN TO 'CARDS'
               ORGANIZATION IS LINE SEQUENTIAL.
       DATA DIVISION.
       FILE SECTION.
       FD CARDS.
       01 CARD-LINE PIC X(40).
       WORKING-STORAGE SECTION.
       01 THE-CARD.
           05 CARD-NAME PIC X(12).
           05 CARD-WORD PIC X(8).
           05 FILLER PIC X(20).
       01 KEPT-CARD PIC X(40).
       01 CARD-KEPT PIC X VALUE 'N'.
       01 NO-CARDS PIC X VALUE 'N'.
       01 WANTED PIC X(12).
       01 TROUBLE PIC X(2) VALUE SPACES.
       01 NO-MORE PIC X VALUE 'N'.
       01 GUESTS PIC 9(4) VALUE 0.
       01 BAGS PIC 9(4) VALUE 0.
       01 GUEST.
           05 GUEST-KIND PIC X(2) VALUE SPACES.
           05 GUEST-BAGS PIC X(2) VALUE SPACES.
           05 GUEST-ROOM PIC X(4) VALUE SPACES.
       01 LAST-GUEST.
           05 LAST-KIND PIC X(2) VALUE SPACES.
           05 LAST-REST PIC X(6) VALUE SPACES.
       PROCEDURE DIVISION.
       ROUND-UP.
           OPEN INPUT CARDS
           PERFORM FLOOR-01
           PERFORM FLOOR-02
           PERFORM FLOOR-03
           PERFORM FLOOR-04
           PERFORM FLOOR-05
           PERFORM FLOOR-06
           PERFORM FLOOR-07
           PERFORM FLOOR-08
           PERFORM FLOOR-09
           PERFORM FLOOR-10
           PERFORM FLOOR-11
           PERFORM FLOOR-12
           PERFORM FLOOR-13
           PERFORM FLOOR-14
           PERFORM FLOOR-15
           PERFORM FLOOR-16
           PERFORM TAKE-GUEST UNTIL NO-MORE = 'Y'
           IF LAST-KIND NOT < '05'
              AND LAST-KIND NOT > '60'
               PERFORM TO-THE-ROOM
           ELSE
               DISPLAY 'NO ROOM'
           END-IF
           CLOSE CARDS
           STOP RUN.
       FLOOR-01.
           MOVE 'FLOOR-01' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-02.
           MOVE 'FLOOR-02' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-03.
           MOVE 'FLOOR-03' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-04.
           MOVE 'FLOOR-04' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-05.
           MOVE 'FLOOR-05' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-06.
           MOVE 'FLOOR-06' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-07.
           MOVE 'FLOOR-07' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-08.
           MOVE 'FLOOR-08' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-09.
           MOVE 'FLOOR-09' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-10.
           MOVE 'FLOOR-10' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-11.
           MOVE 'FLOOR-11' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-12.
           MOVE 'FLOOR-12' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-13.
           MOVE 'FLOOR-13' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-14.
           MOVE 'FLOOR-14' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-15.
           MOVE 'FLOOR-15' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       FLOOR-16.
           MOVE 'FLOOR-16' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES
               PERFORM GIVE-UP
           END-IF.
       TAKE-GUEST.
           MOVE SPACES TO GUEST
           MOVE 'GUEST' TO WANTED
           PERFORM SEEK-CARD
           IF TROUBLE NOT = SPACES AND TROUBLE NOT = 'NO'
               PERFORM GIVE-UP
           END-IF
           IF TROUBLE = 'NO'
               MOVE 'Y' TO NO-MORE
           ELSE
               ADD 1 TO GUESTS
               MOVE GUEST TO LAST-GUEST
           END-IF.
       GIVE-UP.
           DISPLAY 'TROUBLE: ' TROUBLE
           CLOSE CARDS
           STOP RUN.
       TO-THE-ROOM.
           IF GUEST-BAGS = '07'
               ADD 1 TO BAGS
           END-IF
           IF GUESTS > 1
               ADD 1 TO BAGS
           END-IF.
       SEEK-CARD.
           MOVE SPACES TO TROUBLE
           PERFORM NEXT-CARD
           PERFORM NEXT-CARD
               UNTIL CARD-NAME = WANTED OR NO-CARDS = 'Y'
           PERFORM TAKE-NOTES.
       NEXT-CARD.
           IF CARD-KEPT = 'Y'
               MOVE KEPT-CARD TO THE-CARD
               MOVE 'N' TO CARD-KEPT
           ELSE
               IF NO-CARDS = 'Y'
                   MOVE SPACES TO THE-CARD
               ELSE
                   READ CARDS INTO THE-CARD
                       AT END
                           MOVE 'Y' TO NO-CARDS
                           MOVE SPACES TO THE-CARD
                   END-READ
               END-IF
           END-IF
           IF CARD-NAME = 'END'
               MOVE 'Y' TO NO-CARDS
               MOVE SPACES TO THE-CARD
           END-IF.
       TAKE-NOTES.
           PERFORM NEXT-CARD
           IF NO-CARDS = 'N'
               IF CARD-NAME(1:5) = 'NOTE:'
                   EVALUATE CARD-NAME(6:7)
                       WHEN 'TROUBLE'
                           MOVE CARD-WORD TO TROUBLE
                       WHEN 'KIND   '
                           MOVE CARD-WORD TO GUEST-KIND
                       WHEN 'BAGS   '
                           MOVE CARD-WORD TO GUEST-BAGS
                       WHEN 'ROOM   '
                           MOVE CARD-WORD TO GUEST-ROOM
                       WHEN OTHER
                           CONTINUE
                   END-EVALUATE
                   GO TO TAKE-NOTES
               ELSE
                   MOVE THE-CARD TO KEPT-CARD
                   MOVE 'Y' TO CARD-KEPT
               END-IF
           END-IF.
