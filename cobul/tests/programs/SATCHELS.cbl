      *> A left-luggage office: one bag after the other is asked for,
      *> until the office says that there is no other.  Cards behind the
      *> one for the bag say what is on its label; a routine that has
      *> read one card too many holds it back for whoever asks next.
      *> The label is copied when there was a bag, and looked at after
      *> the last one: the bag that was not there has cleared it.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. SATCHELS.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARDS ASSIGN TO 'CARDS'
             ORGANIZATION IS LINE SEQUENTIAL FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD CARDS.
       01 CARD-IN PIC X(30).
       WORKING-STORAGE SECTION.
       01 CARD-ST PIC XX.
       01 CARD.
           05 CARD-KIND PIC X(10).
           05 CARD-TEXT PIC X(20).
       01 HELD-CARD PIC X(30).
       01 IS-HELD PIC X VALUE 'N'.
       01 OUT-OF-CARDS PIC X VALUE 'N'.
       01 NO-OTHER PIC X VALUE 'N'.
       01 ANSWER PIC X(2) VALUE SPACES.
       01 BAGS PIC 9(4) VALUE 0.
       01 LABEL-NOW.
           05 LABEL-TOWN PIC X(6).
           05 LABEL-DAY PIC X(2).
       01 RACK.
           05 RACK-PLACE OCCURS 9 TIMES PIC X(8) VALUE SPACES.
       01 SEEN-TOWN PIC X(6) VALUE SPACES.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARDS
           PERFORM ASK-FOR-BAG UNTIL NO-OTHER = 'Y'
           CLOSE CARDS
           IF SEEN-TOWN = 'LISBON'
             DISPLAY 'BY SEA'
           END-IF
           IF RACK-PLACE(1)(7:2) = '24'
             DISPLAY 'FOR THE HOLIDAY'
           END-IF
           DISPLAY 'BAGS ' BAGS
           GOBACK.
       ASK-FOR-BAG.
           INITIALIZE LABEL-NOW ANSWER
           PERFORM NEXT-CARD
           PERFORM READ-LABEL THRU READ-LABEL-EXIT
           IF ANSWER = 'NO' OR OUT-OF-CARDS = 'Y'
             MOVE 'Y' TO NO-OTHER
           ELSE
             ADD 1 TO BAGS
             MOVE LABEL-TOWN TO SEEN-TOWN
             IF BAGS < 10
               MOVE LABEL-NOW TO RACK-PLACE(BAGS)
             END-IF
           END-IF.
       READ-LABEL.
           PERFORM NEXT-CARD
           IF CARD-KIND(1:4) NOT = 'SET:' OR OUT-OF-CARDS = 'Y'
             MOVE CARD TO HELD-CARD
             MOVE 'Y' TO IS-HELD
             GO TO READ-LABEL-EXIT
           END-IF
           EVALUATE CARD-KIND(5:6)
             WHEN 'ANSWER' MOVE CARD-TEXT TO ANSWER
             WHEN 'TOWN'   MOVE CARD-TEXT TO LABEL-TOWN
             WHEN 'DAY'    MOVE CARD-TEXT TO LABEL-DAY
             WHEN OTHER    CONTINUE
           END-EVALUATE
           GO TO READ-LABEL.
       READ-LABEL-EXIT.
           EXIT.
       NEXT-CARD.
           IF IS-HELD = 'Y'
             MOVE HELD-CARD TO CARD
             MOVE 'N' TO IS-HELD
           ELSE
             MOVE SPACES TO CARD
             READ CARDS INTO CARD
               AT END MOVE 'Y' TO OUT-OF-CARDS
             END-READ
           END-IF.
