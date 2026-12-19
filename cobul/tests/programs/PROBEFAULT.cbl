       IDENTIFICATION DIVISION.
       PROGRAM-ID. PROBEFAULT.
      * A shelf looked up in a table by a number that was read.  For the
      * tests of the probes (-fcobul-probes): a trial may give the number
      * a value with which the lookup reaches far outside the table.  The
      * fault is the trial's, not the copy's: the runtime says so and the
      * copy goes on.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-REC.
           05 IN-SHELF         PIC 9(9).
       01  SHELF-TABLE.
           05 SHELF            OCCURS 10 TIMES.
              10 SHELF-KIND    PIC X.
              10 FILLER        PIC X(999).
       01  WS-KIND             PIC X.
       PROCEDURE DIVISION.
       MAIN-PARA.
           MOVE ALL 'A' TO SHELF-TABLE
           MOVE 'B' TO SHELF-KIND (3)
           ACCEPT IN-REC
           PERFORM LOOK-PARA
           STOP RUN.
       LOOK-PARA.
           MOVE SHELF-KIND (IN-SHELF) TO WS-KIND
           IF WS-KIND = 'B'
              DISPLAY 'SHELF B'
           ELSE
              DISPLAY 'ANOTHER SHELF'
           END-IF.
