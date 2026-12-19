       IDENTIFICATION DIVISION.
       PROGRAM-ID. VIEWPART.
      * A date that is put together part by part.  The record a
      * routine reads sets items by name (as in BYNAME): the month,
      * the day and the year of a card date, each by a record of its
      * own.  The card date is moved as one group into a work area;
      * a second description of that area (REDEFINES) names its parts;
      * and the run date is filled from those, one MOVE a part.  The
      * first test is on the whole run date.  For the tests of
      * direct.py: what an item holds is followed part by part,
      * through the second description, back to the three records.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
           SELECT CARD-FILE ASSIGN TO 'CARDS'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-KIND          PIC X(4).
           05 IN-NAME          PIC X(8).
           05 IN-TEXT          PIC X(6).
       FD  CARD-FILE.
       01  CARD-REC.
           05 CARD-KIND        PIC X(2).
           05 CARD-DATE.
              10 CARD-MM       PIC X(2).
              10 FILLER        PIC X.
              10 CARD-DD       PIC X(2).
              10 FILLER        PIC X.
              10 CARD-YY       PIC X(2).
           05 FILLER           PIC X(70).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  CARD-ST             PIC XX.
       01  IN-END              PIC X VALUE 'N'.
       01  TODAY-PARTS.
           05 T-CC             PIC 99.
           05 T-YY             PIC 99.
           05 T-MM             PIC 99.
           05 T-DD             PIC 99.
       01  EDIT-DATE.
           05 E-MM             PIC XX.
           05 FILLER           PIC X VALUE '/'.
           05 E-DD             PIC XX.
           05 FILLER           PIC X VALUE '/'.
           05 E-YY             PIC XX.
       01  WORK-AREA.
           05 WORK-DATE        PIC X(8).
           05 FILLER           PIC X(72).
       01  WORK-VIEW REDEFINES WORK-AREA.
           05 V-MM             PIC XX.
           05 FILLER           PIC X.
           05 V-DD             PIC XX.
           05 FILLER           PIC X.
           05 V-YY             PIC XX.
           05 FILLER           PIC X(72).
       01  RUN-DATE.
           05 RUN-YY           PIC 99.
           05 RUN-MM           PIC 99.
           05 RUN-DD           PIC 99.
       01  SHIFT-CODE          PIC 9 VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM READ-PARMS
           PERFORM GET-DATE
           IF RUN-DATE NOT NUMERIC
              DISPLAY 'NO RUN DATE'
              GO TO DONE
           END-IF
           IF RUN-MM < 1 OR RUN-MM > 12
              DISPLAY 'NO SUCH MONTH'
              GO TO DONE
           END-IF
           IF RUN-MM = 12 AND RUN-DD > 24
              DISPLAY 'YEAR END RUN'
           END-IF
           IF RUN-YY > 90
              DISPLAY 'AN OLD CARD'
           END-IF.
       DONE.
           CLOSE IN-FILE
           STOP RUN.
       GET-DATE.
           IF CARD-MM = ZERO
              MOVE FUNCTION CURRENT-DATE (1:8) TO TODAY-PARTS
              MOVE T-MM TO E-MM
              MOVE T-DD TO E-DD
              MOVE T-YY TO E-YY
              MOVE EDIT-DATE TO WORK-DATE
              IF SHIFT-CODE = 0
                 NEXT SENTENCE
              ELSE
                 MOVE '01' TO V-DD
           ELSE
              MOVE CARD-DATE TO WORK-DATE.
           MOVE V-MM TO RUN-MM
           MOVE V-DD TO RUN-DD
           MOVE V-YY TO RUN-YY.
       READ-PARMS.
           READ IN-FILE
              AT END MOVE 'Y' TO IN-END
           END-READ
           IF IN-END = 'N' AND IN-KIND = 'PARM'
              EVALUATE IN-NAME
                 WHEN 'MONTH'   MOVE IN-TEXT TO CARD-MM
                 WHEN 'DAY'     MOVE IN-TEXT TO CARD-DD
                 WHEN 'YEAR'    MOVE IN-TEXT TO CARD-YY
                 WHEN 'SHIFT'   MOVE IN-TEXT TO SHIFT-CODE
                 WHEN OTHER     CONTINUE
              END-EVALUATE
              GO TO READ-PARMS
           END-IF.
