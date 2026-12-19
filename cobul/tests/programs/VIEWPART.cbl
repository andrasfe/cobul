       IDENTIFICATION DIVISION.
       PROGRAM-ID. VIEWPART.
      * A key put together part by part.  Records a routine reads set
      * the items of a parcel by name (as in BYNAME): its zone, its
      * shelf, its bin and its weight.  The parcel is moved as one into
      * a buffer; a second description of the buffer (REDEFINES) names
      * its parts; and the pick key is filled from those in another
      * order, one MOVE a part.  The first test is on the whole pick
      * key.  For the tests of direct.py: what an item holds is
      * followed part by part, through the second description, back to
      * the records.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-KIND          PIC X(4).
           05 IN-NAME          PIC X(8).
           05 IN-TEXT          PIC X(4).
           05 IN-NUM           PIC 9(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  IN-END              PIC X VALUE 'N'.
       01  PARCEL.
           05 PC-ZONE          PIC X(3) VALUE SPACES.
           05 PC-SHELF         PIC X(2) VALUE SPACES.
           05 PC-BIN           PIC X(4) VALUE SPACES.
           05 PC-WEIGHT        PIC 9(4) VALUE 0.
       01  BUFFER.
           05 BUF-HEAD         PIC X(13).
           05 FILLER           PIC X(27) VALUE SPACES.
       01  BUF-VIEW REDEFINES BUFFER.
           05 V-ZONE           PIC X(3).
           05 V-SHELF          PIC X(2).
           05 V-BIN            PIC X(4).
           05 FILLER           PIC X(31).
       01  PICK-KEY.
           05 K-BIN            PIC X(4).
           05 K-ZONE           PIC X(3).
           05 K-SHELF          PIC X(2).
       01  HEAVY               PIC X VALUE 'N'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM READ-PARMS
           MOVE PARCEL TO BUF-HEAD
           MOVE V-BIN   TO K-BIN
           MOVE V-ZONE  TO K-ZONE
           MOVE V-SHELF TO K-SHELF
           IF PICK-KEY = 'B017C12A4'
              DISPLAY 'THE FIRST PICK'
           END-IF
           IF K-ZONE = 'C12' AND K-SHELF NOT = 'A4'
              DISPLAY 'ZONE C12, ANOTHER SHELF'
           END-IF
           IF PC-WEIGHT > 2500
              MOVE 'Y' TO HEAVY
           END-IF
           IF HEAVY = 'Y' AND K-BIN(1:1) = 'B'
              DISPLAY 'HEAVY, IN A BULK BIN'
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       READ-PARMS.
           READ IN-FILE
              AT END MOVE 'Y' TO IN-END
           END-READ
           IF IN-END = 'N' AND IN-KIND = 'ITEM'
              EVALUATE IN-NAME
                 WHEN 'ZONE'     MOVE IN-TEXT TO PC-ZONE
                 WHEN 'SHELF'    MOVE IN-TEXT TO PC-SHELF
                 WHEN 'BIN'      MOVE IN-TEXT TO PC-BIN
                 WHEN 'WEIGHT'   MOVE IN-NUM  TO PC-WEIGHT
                 WHEN OTHER      CONTINUE
              END-EVALUATE
              GO TO READ-PARMS
           END-IF.
