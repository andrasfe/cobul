       IDENTIFICATION DIVISION.
       PROGRAM-ID. DLIDEMO.
      * For test_dli.py: EXEC DLI as IMS batch programs have it, and
      * ACCEPT.  Customers (root) and their orders (child) are read; old
      * orders are deleted, a customer with none left as well.
       ENVIRONMENT DIVISION.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  PARM-CARD.
           05  PARM-DAYS          PIC 9(3).
           05  PARM-MODE          PIC X.
               88  MODE-REPORT        VALUE 'R'.
       01  TODAY                  PIC 9(5).
       01  TODAY-X REDEFINES TODAY.
           05  TODAY-YEAR         PIC 99.
           05  TODAY-DAY          PIC 999.
       01  NOW-TIME               PIC 9(8).
       01  NOW-TIME-X REDEFINES NOW-TIME.
           05  NOW-HOUR           PIC 99.
           05  FILLER             PIC 9(6).
       01  CUST-PCB               PIC S9(4) COMP VALUE 2.
       01  KEY-AREA               PIC X(12).
       01  SEGMENT-NAME           PIC X(8) VALUE 'ORDER'.
       01  CHECKPOINT-ID          PIC X(8) VALUE 'CHKP0001'.
       01  ORDERS-LEFT            PIC S9(4) COMP.
       01  DELETED                PIC S9(4) COMP VALUE 0.
       01  MESSAGE-LINE           PIC X(40) VALUE SPACES.
       01  CUSTOMER.
           05  CUST-NO            PIC X(6).
           05  CUST-NAME          PIC X(20).
           05  CUST-CREDIT        PIC S9(7)V99 COMP-3.
       01  ORDER-SEG.
           05  ORDER-NO           PIC X(6).
           05  ORDER-DAY          PIC 9(5).
           05  ORDER-STATE        PIC X.
               88  ORDER-PAID         VALUE 'P'.
       LINKAGE SECTION.
       01  IO-PCB                 PIC X(40).
       01  CUSTOMER-PCB           PIC X(40).
       PROCEDURE DIVISION USING IO-PCB CUSTOMER-PCB.
       MAIN-LINE.
           ACCEPT PARM-CARD FROM SYSIN.
           ACCEPT TODAY FROM DAY.
           ACCEPT NOW-TIME FROM TIME.
           IF PARM-DAYS NOT NUMERIC
               MOVE 90 TO PARM-DAYS
           END-IF.
           IF TODAY-DAY = 366
               MOVE 'LAST DAY OF A LEAP YEAR' TO MESSAGE-LINE
           END-IF.
           IF TODAY-DAY = 366 AND TODAY-YEAR = 23
      *        never: 2023 has no such day
               MOVE 'WHAT DAY IS IT?' TO MESSAGE-LINE
           END-IF.
           IF NOW-HOUR > 23
      *        never
               MOVE 'WHAT TIME IS IT?' TO MESSAGE-LINE
           END-IF.
           PERFORM NEXT-CUSTOMER THRU NEXT-CUSTOMER-EXIT
               UNTIL DIBSTAT = 'GB'.
           EXEC DLI CHKP
               ID(CHECKPOINT-ID)
           END-EXEC.
           GOBACK.

       NEXT-CUSTOMER.
           EXEC DLI GET NEXT
               USING PCB(CUST-PCB)
               SEGMENT(CUSTOMER) INTO(CUSTOMER)
               WHERE(CUSTNO > 'A' AND CREDIT<CUST-CREDIT)
           END-EXEC.
           EVALUATE DIBSTAT
               WHEN SPACES
                   CONTINUE
               WHEN 'GB'
                   GO TO NEXT-CUSTOMER-EXIT
               WHEN OTHER
                   DISPLAY 'CUSTOMER: ' DIBSTAT
                   MOVE 16 TO RETURN-CODE
                   GOBACK
           END-EVALUATE.
           MOVE 0 TO ORDERS-LEFT.
           PERFORM NEXT-ORDER THRU NEXT-ORDER-EXIT
               UNTIL DIBSTAT NOT = SPACES.
           IF DIBSTAT NOT = 'GE'
               MOVE 'ORDERS CUT SHORT' TO MESSAGE-LINE
               GO TO NEXT-CUSTOMER-EXIT
           END-IF.
           IF ORDERS-LEFT = 0 AND NOT MODE-REPORT
               EXEC DLI GU
                   SEGMENT(CUSTOMER) LOCKED
                   INTO(CUSTOMER)
                   KEYFEEDBACK(KEY-AREA)
                   WHERE(CUSTNO=CUST-NO)
               END-EXEC
               IF KEY-AREA(1:6) = 'C00007'
                   MOVE 'BOND' TO MESSAGE-LINE
               END-IF
               EXEC DLI DLET
                   SEGMENT(CUSTOMER) FROM(CUSTOMER)
               END-EXEC
               IF DIBSTAT = SPACES
                   ADD 1 TO DELETED
               END-IF
           END-IF.
       NEXT-CUSTOMER-EXIT.
           EXIT.

       NEXT-ORDER.
           EXEC DLI GNP USING PCB(2)
               SEGMENT((SEGMENT-NAME)) INTO(ORDER-SEG)
               SEGLENGTH(LENGTH OF ORDER-SEG)
           END-EXEC.
           IF DIBSTAT NOT = SPACES
               GO TO NEXT-ORDER-EXIT
           END-IF.
           IF ORDER-PAID AND ORDER-DAY < TODAY - PARM-DAYS
               EXEC DLI DLET SEGMENT(ORDER)
                   FROM(ORDER-SEG)
               END-EXEC
           ELSE
               ADD 1 TO ORDERS-LEFT
           END-IF.
       NEXT-ORDER-EXIT.
           EXIT.
