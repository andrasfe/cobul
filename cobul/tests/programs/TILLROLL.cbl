       IDENTIFICATION DIVISION.
       PROGRAM-ID. TILLROLL.
      * A shop's till roll, read back at the end of the day.  Each of
      * forty customers has a basket on the roll: lines for the
      * things bought (I), for vouchers handed in (V) and for things
      * brought back (R), in any number, and then a line that closes
      * the basket (C).  TAKE-BASKET reads the lines of one basket
      * and gives back how many things were bought, what they came
      * to, what the vouchers took off and whether anything was
      * brought back.  When the roll is at its end it is not read
      * again and every basket is an empty one.  What is done with a
      * basket is in ONE-CUSTOMER; TAKE-BASKET and ONE-LINE are the
      * till's routine.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ROLL-FILE ASSIGN TO 'ROLL'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS ROLL-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  ROLL-FILE.
       01  ROLL-LINE           PIC X(40).
       WORKING-STORAGE SECTION.
       01  ROLL-ST             PIC XX.
       01  LINE-IN.
           05 LN-KIND          PIC X.
           05 LN-PENCE         PIC 9(5).
           05 LN-WHAT          PIC X(20).
           05 FILLER           PIC X(14).
       01  ROLL-OVER           PIC X VALUE 'N'.
       01  BASKET-SHUT         PIC X VALUE 'N'.
       01  B-THINGS            PIC 9(3) VALUE 0.
       01  B-PENCE             PIC 9(7) VALUE 0.
       01  B-VOUCHERS          PIC 9(7) VALUE 0.
       01  B-BACK              PIC X VALUE 'N'.
       01  CUSTOMER            PIC 9(3) VALUE 0.
       01  DAY-PENCE           PIC 9(9) VALUE 0.
       01  EMPTY-BASKETS       PIC 9(3) VALUE 0.
       01  BIG-BASKETS         PIC 9(3) VALUE 0.
       01  TO-PAY              PIC S9(7) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT ROLL-FILE
           PERFORM ONE-CUSTOMER VARYING CUSTOMER FROM 1 BY 1
                   UNTIL CUSTOMER > 40
           IF BIG-BASKETS > 1
              DISPLAY 'MORE THAN ONE BIG BASKET'
           END-IF
           IF EMPTY-BASKETS < 35
              DISPLAY 'A BUSY DAY'
           END-IF
           IF DAY-PENCE > 250000
              DISPLAY 'A GOOD DAY'
           END-IF
           CLOSE ROLL-FILE
           STOP RUN.
       ONE-CUSTOMER.
           PERFORM TAKE-BASKET
           ADD B-PENCE TO DAY-PENCE
           IF B-THINGS = 0
              ADD 1 TO EMPTY-BASKETS
           ELSE
              IF B-THINGS > 5
                 ADD 1 TO BIG-BASKETS
                 IF B-PENCE < 600
                    DISPLAY 'MANY SMALL THINGS'
                 END-IF
              END-IF
              IF B-THINGS = 3
                 DISPLAY 'THREE THINGS'
              END-IF
           END-IF
           COMPUTE TO-PAY = B-PENCE - B-VOUCHERS
           IF TO-PAY < 0
              DISPLAY 'THE SHOP OWES THE CUSTOMER'
           END-IF
           IF B-BACK = 'Y'
              IF B-THINGS = 0
                 DISPLAY 'ONLY BROUGHT THINGS BACK'
              ELSE
                 DISPLAY 'BOUGHT AND BROUGHT BACK'
              END-IF
           END-IF
           IF CUSTOMER = 9
              IF B-THINGS > 7
                 DISPLAY 'THE NINTH HAS A FULL BASKET'
              END-IF
           END-IF
           IF CUSTOMER = 22
              IF B-VOUCHERS > 500 AND B-THINGS = 2
                 DISPLAY 'TWO THINGS AND A BIG VOUCHER FOR THE 22ND'
              END-IF
           END-IF
           IF CUSTOMER = 37
              IF B-PENCE > 12000
                 DISPLAY 'A LARGE SUM NEAR CLOSING'
              END-IF
           END-IF.
       TAKE-BASKET.
           MOVE 0 TO B-THINGS
           MOVE 0 TO B-PENCE
           MOVE 0 TO B-VOUCHERS
           MOVE 'N' TO B-BACK
           MOVE 'N' TO BASKET-SHUT
           PERFORM ONE-LINE UNTIL BASKET-SHUT = 'Y'.
       ONE-LINE.
           IF ROLL-OVER = 'Y'
              MOVE 'Y' TO BASKET-SHUT
              EXIT PARAGRAPH
           END-IF
           READ ROLL-FILE INTO LINE-IN
              AT END
                 MOVE 'Y' TO ROLL-OVER
                 MOVE 'Y' TO BASKET-SHUT
                 MOVE SPACES TO LINE-IN
           END-READ
           IF LN-PENCE NOT NUMERIC
              MOVE 0 TO LN-PENCE
           END-IF
           EVALUATE LN-KIND
              WHEN 'C'
                 MOVE 'Y' TO BASKET-SHUT
              WHEN 'I'
                 ADD 1 TO B-THINGS
                 ADD LN-PENCE TO B-PENCE
              WHEN 'V'
                 ADD LN-PENCE TO B-VOUCHERS
              WHEN 'R'
                 MOVE 'Y' TO B-BACK
                 IF B-PENCE > LN-PENCE
                    SUBTRACT LN-PENCE FROM B-PENCE
                 END-IF
              WHEN OTHER
                 CONTINUE
           END-EVALUATE.
