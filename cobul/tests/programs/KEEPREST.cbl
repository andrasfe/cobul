       IDENTIFICATION DIVISION.
       PROGRAM-ID. KEEPREST.
      * An item set whole by a record that names it (as in BYNAME): a
      * lot number of plant, line and shift, seen through a second
      * description.  The tests ask for one plant and then for a line
      * number past a limit: a record that changes the line has to
      * keep the plant the lot had.  For the tests of direct.py: a
      * record put in to change one part of such an item says what the
      * last record of the same name said in the other parts.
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
           05 IN-TEXT          PIC X(8).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  IN-END              PIC X VALUE 'N'.
       01  P-LOT               PIC X(6) VALUE SPACES.
       01  P-LOT-VIEW REDEFINES P-LOT.
           05 LOT-PLANT        PIC XX.
           05 LOT-LINE         PIC 99.
           05 LOT-SHIFT        PIC XX.
       01  P-OWNER             PIC X(4) VALUE SPACES.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM READ-PARMS
           IF LOT-PLANT = 'K7'
              DISPLAY 'PLANT K7'
              IF LOT-LINE IS NUMERIC
                 IF LOT-LINE > 40
                    DISPLAY 'K7, A HIGH LINE'
                    IF LOT-SHIFT = 'NN'
                       DISPLAY 'K7, HIGH LINE, NIGHT SHIFT'
                    END-IF
                 END-IF
              END-IF
           END-IF
           IF P-OWNER = 'ACME'
              DISPLAY 'ACME'
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       READ-PARMS.
           READ IN-FILE
              AT END MOVE 'Y' TO IN-END
           END-READ
           IF IN-END = 'N' AND IN-KIND = 'PARM'
              EVALUATE IN-NAME
                 WHEN 'LOT'      MOVE IN-TEXT TO P-LOT
                 WHEN 'OWNER'    MOVE IN-TEXT TO P-OWNER
                 WHEN OTHER      CONTINUE
              END-EVALUATE
              GO TO READ-PARMS
           END-IF.
