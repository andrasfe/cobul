       IDENTIFICATION DIVISION.
       PROGRAM-ID. ENDSOON.
      * A job that checks, after every step, a code the step left, and
      * ends when it is not zero.  The check has gone both ways after
      * the first step, in runs that the date test stopped; the runs
      * that pass the date test end at the same check after the second
      * step, where the code is another one.  For the tests of
      * direct.py: what is behind that is reached from the runs that got
      * furthest in, by turning the decisions they made on their way
      * out, not from the many that the date test stopped.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-REC.
           05 IN-CODE-1        PIC XX.
           05 IN-DATE          PIC X(6).
           05 IN-CODE-2        PIC XX.
           05 IN-KIND          PIC X.
           05 IN-AMOUNT        PIC 9(4).
       01  WS-CODE             PIC XX.
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT IN-REC
           MOVE IN-CODE-1 TO WS-CODE
           PERFORM CHECK-PARA
           IF IN-DATE NOT NUMERIC
              DISPLAY 'NO DATE'
           ELSE
              MOVE IN-CODE-2 TO WS-CODE
              PERFORM CHECK-PARA
              PERFORM WORK-PARA
           END-IF
           STOP RUN.
       CHECK-PARA.
           IF WS-CODE NOT = '00'
              PERFORM FAIL-PARA
           END-IF.
       FAIL-PARA.
           DISPLAY 'STEP FAILED: ' WS-CODE
           STOP RUN.
       WORK-PARA.
           EVALUATE IN-KIND
              WHEN 'A'
                 IF IN-AMOUNT > 1000
                    DISPLAY 'A LARGE ONE'
                 ELSE
                    DISPLAY 'A SMALL ONE'
                 END-IF
              WHEN 'B'
                 DISPLAY 'KIND B'
              WHEN OTHER
                 DISPLAY 'ANOTHER KIND'
           END-EVALUATE.
