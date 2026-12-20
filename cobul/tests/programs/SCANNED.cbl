       IDENTIFICATION DIVISION.
       PROGRAM-ID. SCANNED.
      * For scan.py: three ways an item a decision tests has its value.
      * The date is copied from the record part by part; the total is
      * worked out from the record; the mark is a literal that is set
      * when an earlier decision goes one way.  Changing the bytes of
      * the record in a copy of a run tells them apart.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-YEAR          PIC XX.
           05 IN-MONTH         PIC XX.
           05 IN-AMOUNT        PIC 9(5).
           05 IN-KIND          PIC X.
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  WS-DATE.
           05 WS-YEAR          PIC XX.
           05 WS-MONTH         PIC XX.
       01  WS-TOTAL            PIC 9(7) VALUE 0.
       01  WS-MARK             PIC X VALUE 'N'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           READ IN-FILE
           MOVE IN-YEAR TO WS-YEAR
           MOVE IN-MONTH TO WS-MONTH
           IF IN-KIND = 'X'
              MOVE 'Y' TO WS-MARK
           END-IF
           PERFORM CHECK-PARA
           CLOSE IN-FILE
           STOP RUN.
       CHECK-PARA.
           IF WS-DATE NOT NUMERIC
              DISPLAY 'NO DATE'
           ELSE
              ADD IN-AMOUNT TO WS-TOTAL
              IF WS-TOTAL > 500
                 DISPLAY 'LARGE'
              END-IF
           END-IF
           IF WS-MARK = 'Y'
              DISPLAY 'MARKED'
           END-IF.
