       IDENTIFICATION DIVISION.
       PROGRAM-ID. PROBEPAIR.
      * A day of a month, and a kind with a class, looked at by a routine
      * that is used for one date after another: each is copied into the
      * routine's own items first.  Some of its tests no one input
      * turns: a month and a day that are no date together, a kind and a
      * class that go together.  For the tests of the probes
      * (-fcobul-probes): two inputs of a probe are given values at once,
      * and what is found is put where the routine's items were copied
      * from that time (the second date, not the first).
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-REC.
           05 IN-FIRST.
              10 IN-FIRST-MONTH   PIC 99.
              10 IN-FIRST-DAY     PIC 99.
           05 IN-SECOND.
              10 IN-SECOND-MONTH  PIC 99.
              10 IN-SECOND-DAY    PIC 99.
           05 IN-KIND             PIC X.
           05 IN-CLASS            PIC X.
       01  WS-DATE.
           05 WS-MONTH            PIC 99.
              88 A-MONTH                 VALUES 1 THRU 12.
              88 A-SHORT-MONTH           VALUES 4 6 9 11.
              88 FEBRUARY                VALUE 2.
           05 WS-DAY              PIC 99.
              88 A-DAY                   VALUES 1 THRU 31.
       01  WS-WHICH               PIC X(6).
       01  WS-BAD                 PIC 9 VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT IN-REC
           MOVE 'FIRST' TO WS-WHICH
           MOVE IN-FIRST TO WS-DATE
           PERFORM DATE-PARA THRU DATE-EXIT
           MOVE 'SECOND' TO WS-WHICH
           MOVE IN-SECOND TO WS-DATE
           PERFORM DATE-PARA THRU DATE-EXIT
           IF WS-BAD = 0
              PERFORM KIND-PARA
           END-IF
           STOP RUN.
       DATE-PARA.
           IF NOT A-MONTH
              DISPLAY WS-WHICH ': NO SUCH MONTH'
              ADD 1 TO WS-BAD
              GO TO DATE-EXIT
           END-IF
           IF NOT A-DAY
              DISPLAY WS-WHICH ': NO SUCH DAY'
              ADD 1 TO WS-BAD
              GO TO DATE-EXIT
           END-IF
           IF A-SHORT-MONTH AND WS-DAY = 31
              DISPLAY WS-WHICH ': THE MONTH HAS 30 DAYS'
              ADD 1 TO WS-BAD
              GO TO DATE-EXIT
           END-IF
           IF FEBRUARY AND WS-DAY > 29
              DISPLAY WS-WHICH ': FEBRUARY IS SHORTER'
              ADD 1 TO WS-BAD
           END-IF.
       DATE-EXIT.
           EXIT.
       KIND-PARA.
           IF IN-KIND = 'Q' AND IN-CLASS = '7'
              DISPLAY 'A SPECIAL ONE'
           ELSE
              DISPLAY 'AN ORDINARY ONE'
           END-IF.
