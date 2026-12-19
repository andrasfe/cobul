       IDENTIFICATION DIVISION.
       PROGRAM-ID. PROBECALC.
      * A price worked out from what was read, in steps, and tested at
      * the end of the paragraph that works it out.  For the tests of
      * the probes (-fcobul-probes): the statements of WORK-PARA that
      * lead to each decision are compiled again, and the runtime runs
      * them with values of its own, in a copy stopped where WORK-PARA
      * begins, without running the program.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-REC.
           05 IN-PRICE         PIC 9(5)V99.
           05 IN-QTY           PIC 9(3).
           05 IN-RATE          PIC 9V999.
           05 IN-CODE          PIC X(4).
       01  WS-GROSS            PIC S9(9)V99 COMP-3.
       01  WS-TAX              PIC S9(7)V99.
       01  WS-NET              PIC S9(9)V99.
       01  WS-PART             PIC X(2).
       01  WS-COUNT            PIC 9(3) VALUE 0.
       01  WS-KIND             PIC X VALUE SPACE.
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT IN-REC
           PERFORM WORK-PARA
           STOP RUN.
       WORK-PARA.
           COMPUTE WS-GROSS = IN-PRICE * IN-QTY
           COMPUTE WS-TAX ROUNDED = WS-GROSS * IN-RATE
              ON SIZE ERROR MOVE 0 TO WS-TAX
           END-COMPUTE
           SUBTRACT WS-TAX FROM WS-GROSS GIVING WS-NET
           MOVE IN-CODE(3:2) TO WS-PART
           ADD 1 TO WS-COUNT
           DISPLAY 'NET ' WS-NET
           IF WS-NET > 123456.78 AND WS-PART = 'ZZ'
              MOVE 'B' TO WS-KIND
           ELSE
              IF WS-COUNT > 1
                 MOVE 'M' TO WS-KIND
              END-IF
           END-IF
           EVALUATE WS-KIND
              WHEN 'B'
                 DISPLAY 'BIG'
              WHEN OTHER
                 DISPLAY 'SMALL'
           END-EVALUATE
           IF IN-QTY = 7
              DISPLAY 'SEVEN'
           END-IF.
