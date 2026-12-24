      *> A desk with two ways to look something up: with the switch on,
      *> a routine reads slips until one bears the name of what is
      *> asked; with it off, the files themselves are read by key.  What
      *> is not found is what most of the work is for.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. TWOWAY.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT SLIPS ASSIGN TO "SLIPS"
               ORGANIZATION LINE SEQUENTIAL
               FILE STATUS IS SLIP-STATUS.
           SELECT OWNERS ASSIGN TO "OWNERS"
               ORGANIZATION INDEXED ACCESS RANDOM
               RECORD KEY IS OWNER-KEY FILE STATUS IS OWNER-STATUS.
           SELECT GOODS ASSIGN TO "GOODS"
               ORGANIZATION INDEXED ACCESS RANDOM
               RECORD KEY IS GOOD-KEY FILE STATUS IS GOOD-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  SLIPS.
       01  SLIP.
           05  SLIP-NAME           PIC X(8).
           05  SLIP-CODE           PIC XX.
           05  SLIP-TEXT           PIC X(10).
       FD  OWNERS.
       01  OWNER-REC.
           05  OWNER-KEY           PIC 9(5).
           05  OWNER-KIND          PIC X.
       FD  GOODS.
       01  GOOD-REC.
           05  GOOD-KEY            PIC 9(5).
           05  GOOD-KIND           PIC X.
           05  GOOD-COUNT          PIC 9(3).
       WORKING-STORAGE SECTION.
       01  SLIP-STATUS             PIC XX.
       01  OWNER-STATUS            PIC XX.
       01  GOOD-STATUS             PIC XX.
       01  ASKED                   PIC X(8).
       01  SWITCH                  PIC X VALUE "N".
       01  SLIPS-DONE              PIC X VALUE "N".
       01  ORDER-REC.
           05  ORDER-NO            PIC 9(5).
           05  ORDER-KIND          PIC X.
           05  ORDER-PLACE         PIC X(4).
       01  NO-GOODS                PIC X VALUE "N".
           88  GOODS-MISSING       VALUE "Y".
       01  ORDERS-DONE             PIC X VALUE "N".
       01  N                       PIC 9(3) VALUE 0.
       01  TOTAL                   PIC 9(7) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-LINE.
           PERFORM START-SLIPS.
           PERFORM ONE-ORDER UNTIL ORDERS-DONE = "Y" OR N > 40.
           DISPLAY "TOTAL " TOTAL.
           STOP RUN.
       ONE-ORDER.
           ADD 1 TO N.
           MOVE "ORDER" TO ASKED.
           PERFORM NEXT-SLIP.
           IF SLIPS-DONE = "Y"
               MOVE "Y" TO ORDERS-DONE
           ELSE
               MOVE SLIP-TEXT TO ORDER-REC
               PERFORM OWNER-OF
               IF OWNER-STATUS = "00" OR "23"
                   PERFORM GOODS-OF THRU GOODS-OF-EXIT
                   IF GOODS-MISSING
                       PERFORM MISSING-WORK
                   END-IF
               END-IF
           END-IF.
       OWNER-OF.
           MOVE ORDER-NO TO OWNER-KEY.
           IF SWITCH = "Y"
               MOVE "OWNER" TO ASKED
               PERFORM NEXT-SLIP
               MOVE SLIP-CODE TO OWNER-STATUS
           ELSE
               READ OWNERS
                   INVALID KEY MOVE SPACE TO OWNER-KIND
               END-READ
           END-IF.
           IF SWITCH = "Y" AND OWNER-STATUS = "23"
               MOVE SPACE TO OWNER-KIND
           END-IF.
       GOODS-OF.
           MOVE "N" TO NO-GOODS.
           MOVE ORDER-NO TO GOOD-KEY.
           IF SWITCH = "Y"
               MOVE "GOODS" TO ASKED
               PERFORM NEXT-SLIP
               MOVE SLIP-CODE TO GOOD-STATUS
           ELSE
               READ GOODS
                   INVALID KEY SET GOODS-MISSING TO TRUE
                       GO TO GOODS-OF-EXIT
               END-READ
           END-IF.
           ADD 1 TO TOTAL.
       GOODS-OF-EXIT.
           EXIT.
       MISSING-WORK.
           IF ORDER-KIND = "A"
               ADD 10 TO TOTAL
           END-IF.
           IF ORDER-KIND = "B"
               ADD 20 TO TOTAL
           END-IF.
           IF ORDER-PLACE = "EAST"
               ADD 30 TO TOTAL
           END-IF.
           IF ORDER-PLACE = "WEST"
               ADD 40 TO TOTAL
           END-IF.
           IF ORDER-NO > 70000 AND ORDER-KIND = "C"
               ADD 50 TO TOTAL
           END-IF.
       START-SLIPS.
           OPEN INPUT SLIPS.
           READ SLIPS AT END MOVE "Y" TO SLIPS-DONE END-READ.
           IF SLIP-NAME = "SWITCH" AND SLIP-CODE = "ON"
               MOVE "Y" TO SWITCH
           ELSE
               OPEN INPUT OWNERS GOODS
           END-IF.
       NEXT-SLIP.
           MOVE SPACES TO SLIP-CODE SLIP-TEXT.
           PERFORM READ-SLIP WITH TEST AFTER
               UNTIL SLIPS-DONE = "Y" OR SLIP-NAME = ASKED.
       READ-SLIP.
           READ SLIPS AT END MOVE "Y" TO SLIPS-DONE END-READ.
