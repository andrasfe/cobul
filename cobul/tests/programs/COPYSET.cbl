       IDENTIFICATION DIVISION.
       PROGRAM-ID. COPYSET.
      * Items are set by name from the records a routine reads (as in
      * BYNAME).  What the main line tests is not one of them but a
      * copy of one; and for a date a copy of three: the year, the
      * month and the day are each set by a record of their own, and
      * the first test is on all six digits together.  For the tests
      * of direct.py: the records that set an item are looked for
      * where the item is a copy from, and an item is set part by part
      * when no record sets it whole.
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
           05 IN-TEXT          PIC X(6).
           05 IN-NUM           PIC 9(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  IN-END              PIC X VALUE 'N'.
       01  P-TODAY             VALUE SPACES.
           05 P-TODAY-YY       PIC 99.
           05 P-TODAY-MM       PIC 99.
           05 P-TODAY-DD       PIC 99.
       01  P-GIVEN             PIC X(6) VALUE SPACES.
       01  P-SWITCH            PIC X VALUE 'N'.
       01  P-KIND              PIC X(6) VALUE SPACES.
       01  RUN-DATE.
           05 RUN-YY           PIC 99.
           05 RUN-MM           PIC 99.
           05 RUN-DD           PIC 99.
       01  RUN-KIND            PIC X(6).
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM READ-PARMS
           IF P-SWITCH = 'G'
              MOVE P-GIVEN TO RUN-DATE
           ELSE
              MOVE P-TODAY TO RUN-DATE
           END-IF
           IF RUN-DATE NOT NUMERIC
              DISPLAY 'NO DATE'
              GO TO DONE
           END-IF
           IF RUN-MM < 1 OR RUN-MM > 12
              DISPLAY 'NO SUCH MONTH'
              GO TO DONE
           END-IF
           IF RUN-MM = 12 AND RUN-DD = 31
              DISPLAY 'THE LAST DAY OF A YEAR'
           END-IF
           IF RUN-YY < 50
              DISPLAY 'THIS CENTURY'
           END-IF
           MOVE P-KIND TO RUN-KIND
           IF RUN-KIND = 'FULL'
              DISPLAY 'A FULL RUN'
           ELSE
              IF RUN-KIND = 'SHORT' AND P-SWITCH = 'G'
                 DISPLAY 'SHORT, DATE GIVEN'
              END-IF
           END-IF.
       DONE.
           CLOSE IN-FILE
           STOP RUN.
       READ-PARMS.
           READ IN-FILE
              AT END MOVE 'Y' TO IN-END
           END-READ
           IF IN-END = 'N' AND IN-KIND = 'PARM'
              EVALUATE IN-NAME
                 WHEN 'YEAR'    MOVE IN-NUM  TO P-TODAY-YY
                 WHEN 'MONTH'   MOVE IN-NUM  TO P-TODAY-MM
                 WHEN 'DAY'     MOVE IN-NUM  TO P-TODAY-DD
                 WHEN 'GIVEN'   MOVE IN-TEXT TO P-GIVEN
                 WHEN 'SWITCH'  MOVE IN-TEXT TO P-SWITCH
                 WHEN 'KIND'    MOVE IN-TEXT TO P-KIND
                 WHEN OTHER     CONTINUE
              END-EVALUATE
              GO TO READ-PARMS
           END-IF.
