       IDENTIFICATION DIVISION.
       PROGRAM-ID. PROBEGROUP.
      * A date in three parts, each asked for by itself, that has to be a
      * number as a whole before it is looked at any further.  No part
      * alone makes it one: a decision that asks something of several
      * inputs at once.  For the tests of the probes (-fcobul-probes): no
      * input alone changes anything, so a few values of each are tried
      * in every combination, and from one with which the test holds the
      * ranges of each part are worked out.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-YEAR             PIC XX.
       01  IN-MONTH            PIC XX.
       01  IN-DAY              PIC XX.
       01  WS-DATE.
           05 WS-YEAR          PIC XX.
           05 WS-MONTH         PIC XX.
           05 WS-DAY           PIC XX.
       01  WS-DATE-N REDEFINES WS-DATE PIC 9(6).
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT IN-YEAR
           ACCEPT IN-MONTH
           ACCEPT IN-DAY
           PERFORM CHECK-PARA
           STOP RUN.
       CHECK-PARA.
           MOVE IN-YEAR TO WS-YEAR
           MOVE IN-MONTH TO WS-MONTH
           MOVE IN-DAY TO WS-DAY
           IF WS-DATE NOT NUMERIC
              DISPLAY 'NO DATE'
           ELSE
              IF WS-DATE-N > 991231
                 DISPLAY 'TOO LATE'
              ELSE
                 IF WS-MONTH = '02' AND WS-DAY > '29'
                    DISPLAY 'NO SUCH DAY'
                 ELSE
                    DISPLAY 'A DATE'
                 END-IF
              END-IF
           END-IF.
