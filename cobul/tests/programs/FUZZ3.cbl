       IDENTIFICATION DIVISION.
       PROGRAM-ID. FUZZ3.
      * For the paragraph fuzzer (cobul/parafuzz.py): an item tested
      * piece by piece, and a text compared for order after a copy.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-AMT           PIC X(6) VALUE SPACES.
       01  IN-MONTH         PIC XX VALUE '07'.
       01  WS-MONTH         PIC XX.
       01  WS-RESULT        PIC X(12) VALUE SPACES.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM AMOUNT-PARA
           DISPLAY 'RESULT=' WS-RESULT
           PERFORM MONTH-PARA
           DISPLAY 'RESULT=' WS-RESULT
           STOP RUN.
       AMOUNT-PARA.
           EVALUATE TRUE
               WHEN IN-AMT (1:1) NOT = '-' AND '+'
                   MOVE 'BAD-SIGN' TO WS-RESULT
               WHEN IN-AMT (2:2) NOT NUMERIC
                   MOVE 'BAD-WHOLE' TO WS-RESULT
               WHEN IN-AMT (4:1) NOT = '.'
                   MOVE 'BAD-POINT' TO WS-RESULT
               WHEN IN-AMT (5:2) NOT NUMERIC
                   MOVE 'BAD-CENTS' TO WS-RESULT
               WHEN OTHER
                   MOVE 'AMOUNT-OK' TO WS-RESULT
           END-EVALUATE.
       MONTH-PARA.
           MOVE IN-MONTH TO WS-MONTH
           IF WS-MONTH > '12' AND WS-MONTH < '14'
               MOVE 'TOO-LATE' TO WS-RESULT
           ELSE
               MOVE 'MONTH-OK' TO WS-RESULT
           END-IF.
