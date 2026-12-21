       IDENTIFICATION DIVISION.
       PROGRAM-ID. SETEARLY.
      * A day at a weigh station.  The first record says which rules
      * are on that day; the records after it are lorries.  A rule is
      * looked at only where a lorry gives cause, and what it says was
      * set long before, when the first record was read: by then no
      * input is tested any more, only what the program set.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT DAY-FILE ASSIGN TO 'DAY'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS DAY-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  DAY-FILE.
       01  DAY-REC.
           05 REC-KIND         PIC X.
           05 REC-NIGHT        PIC X.
           05 REC-WIDE         PIC X.
           05 REC-TOLL         PIC X.
           05 REC-WEIGHT       PIC 9(5).
           05 REC-WIDTH        PIC 9(3).
           05 REC-HOUR         PIC 99.
       WORKING-STORAGE SECTION.
       01  DAY-ST              PIC XX.
       01  DAY-END             PIC X VALUE 'N'.
       01  NIGHT-BAN           PIC X VALUE 'N'.
       01  WIDE-BAN            PIC X VALUE 'N'.
       01  TOLL-DUE            PIC X VALUE 'N'.
       01  TURNED-BACK         PIC 9(4) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT DAY-FILE
           READ DAY-FILE
              AT END
                 DISPLAY 'NO DAY'
                 CLOSE DAY-FILE
                 STOP RUN
           END-READ
           IF REC-KIND NOT = 'R'
              DISPLAY 'NO RULES'
              CLOSE DAY-FILE
              STOP RUN
           END-IF
           IF REC-NIGHT = 'Y'
              PERFORM NIGHT-RULE
           END-IF
           IF REC-WIDE = 'Y'
              PERFORM WIDE-RULE
           END-IF
           IF REC-TOLL = 'Y'
              PERFORM TOLL-RULE
           END-IF
           PERFORM UNTIL DAY-END = 'Y'
              READ DAY-FILE
                 AT END
                    MOVE 'Y' TO DAY-END
                 NOT AT END
                    PERFORM ONE-LORRY
              END-READ
           END-PERFORM
           CLOSE DAY-FILE
           STOP RUN.
       NIGHT-RULE.
           DISPLAY 'NO LORRIES AT NIGHT'
           MOVE 'Y' TO NIGHT-BAN.
       WIDE-RULE.
           DISPLAY 'NO WIDE LOADS'
           MOVE 'Y' TO WIDE-BAN.
       TOLL-RULE.
           DISPLAY 'A TOLL FOR THE HEAVY ONES'
           MOVE 'Y' TO TOLL-DUE.
       ONE-LORRY.
           IF REC-HOUR > 21
              PERFORM LATE-ONE
           END-IF
           IF REC-WIDTH > 255
              PERFORM WIDE-ONE
           END-IF
           IF REC-WEIGHT > 7500
              PERFORM HEAVY-ONE
           END-IF.
       LATE-ONE.
           IF NIGHT-BAN = 'Y'
              ADD 1 TO TURNED-BACK
              DISPLAY 'TOO LATE'
           ELSE
              DISPLAY 'LATE, LET THROUGH'
           END-IF.
       WIDE-ONE.
           IF WIDE-BAN = 'Y'
              ADD 1 TO TURNED-BACK
              DISPLAY 'TOO WIDE'
           ELSE
              DISPLAY 'WIDE, LET THROUGH'
           END-IF.
       HEAVY-ONE.
           IF TOLL-DUE = 'Y'
              DISPLAY 'TOLL'
           ELSE
              DISPLAY 'NO TOLL'
           END-IF.
