       IDENTIFICATION DIVISION.
       PROGRAM-ID. BENCH.
      * For measuring speed (cobul/tests/bench.py): a paragraph performed
      * WS-TIMES times, with some arithmetic and a decision in it.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-TIMES         PIC 9(9) VALUE 1000000.
       01  WS-I             PIC 9(9) VALUE 0.
       01  WS-SUM           PIC S9(15) COMP-3 VALUE 0.
       01  WS-EVEN          PIC 9(9) VALUE 0.
       01  WS-Q             PIC 9(9).
       01  WS-R             PIC 9(9).
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM WORK-PARA VARYING WS-I FROM 1 BY 1
               UNTIL WS-I > WS-TIMES
           DISPLAY 'SUM=' WS-SUM ' EVEN=' WS-EVEN
           STOP RUN.
       WORK-PARA.
           ADD WS-I TO WS-SUM
           DIVIDE WS-I BY 2 GIVING WS-Q REMAINDER WS-R
           IF WS-R = 0
               ADD 1 TO WS-EVEN
           END-IF.
