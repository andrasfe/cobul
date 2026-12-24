      * A run of many events: every record is held against a table of
      * two hundred.  What it asks last is come to after some 240,000.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. LONGRUN.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 W-IN PIC X.
       01 W-N PIC 9(6) VALUE 0.
       01 W-HITS PIC 9(6) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-P.
           ACCEPT W-IN.
           PERFORM LOOK-P 80000 TIMES.
           IF W-IN = 'Q' DISPLAY 'Q' W-HITS.
           STOP RUN.
       LOOK-P.
           ADD 1 TO W-N.
           IF W-N > 79990 ADD 1 TO W-HITS.
