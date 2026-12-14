       IDENTIFICATION DIVISION.
       PROGRAM-ID. CICSRUN.
      * Runs one CICS program as CICS would start it (cobul stage 5):
      * CALLs the program named on the command line with an EXEC
      * interface block and a communication area.
      *
      * Under a cobul controller, the first stop is this program's
      * start: set EIBCALEN, EIBAID, EIBTRNID and CICS-COMMAREA there
      * (they are entry values), then continue.  The program's EXEC CICS
      * commands arrive as external_pending stops of a CALL 'CICS'.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  CICS-PROGRAM     PIC X(8) VALUE SPACES.
       COPY DFHEIBLK.
       01  CICS-COMMAREA    PIC X(32767) VALUE LOW-VALUES.
       PROCEDURE DIVISION.
       CICSRUN-MAIN.
           IF CICS-PROGRAM = SPACES
               ACCEPT CICS-PROGRAM FROM COMMAND-LINE
           END-IF
           CALL CICS-PROGRAM USING DFHEIBLK CICS-COMMAREA
           STOP RUN.
