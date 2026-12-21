       IDENTIFICATION DIVISION.
       PROGRAM-ID. TIMEDIFF.
      * For follow.py: the difference of two times, with a borrow, from
      * a record.  A record of bytes that are no digits (zero bytes,
      * blanks, HIGH-VALUES: what an empty record holds) still has a
      * difference: arithmetic takes an item that begins with
      * HIGH-VALUE or LOW-VALUE as more, or less, than any number of
      * its size, which a comparison does not.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-H1            PIC 99.
           05 IN-M1            PIC 99.
           05 IN-H2            PIC 99.
           05 IN-M2            PIC 99.
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  WS-TEMPS.
           05 WS-T-M           PIC S99.
           05 WS-T-H           PIC S99.
       01  WS-OUT-M            PIC 99.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           READ IN-FILE
           MOVE ZERO TO WS-TEMPS
           COMPUTE WS-T-M = IN-M1 - IN-M2
           IF WS-T-M < 0
              COMPUTE WS-OUT-M = WS-T-M + 60
              ADD 1 TO WS-T-H
           ELSE
              MOVE WS-T-M TO WS-OUT-M
           END-IF
           COMPUTE WS-T-H = IN-H1 - IN-H2 - WS-T-H
           IF WS-T-H < 0
              DISPLAY 'NEGATIVE'
           ELSE
              DISPLAY 'NOT NEGATIVE'
           END-IF
           IF WS-OUT-M > 30
              DISPLAY 'LATE'
           END-IF
           CLOSE IN-FILE
           STOP RUN.
