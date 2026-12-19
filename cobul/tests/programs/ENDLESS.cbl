       IDENTIFICATION DIVISION.
       PROGRAM-ID. ENDLESS.
      * A loop that ends when a routine it calls says there is no more
      * (a code of 100), behind a test of what was read.  When nothing
      * gives the routine's code, it stays as it was and the loop never
      * ends.  For the tests of direct.py: a change that makes the run
      * go into such a loop is not thrown away; the run is given what
      * ends the loop, and the outcomes past it are taken.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-MODE          PIC X(4).
           05 IN-LIMIT         PIC 9(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  ROW-CODE            PIC S9(4) COMP VALUE 0.
       01  ROW-VALUE           PIC 9(4) VALUE 0.
       01  ROW-COUNT           PIC 9(6) VALUE 0.
       01  ROW-TOTAL           PIC 9(8) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           READ IN-FILE
              AT END MOVE SPACES TO IN-REC
           END-READ
           IF IN-MODE = 'SCAN'
              PERFORM UNTIL ROW-CODE = 100
                 CALL 'NEXTROW' USING ROW-VALUE ROW-CODE
                 IF ROW-CODE = 0
                    ADD 1 TO ROW-COUNT
                    ADD ROW-VALUE TO ROW-TOTAL
                 END-IF
              END-PERFORM
              IF ROW-COUNT > 2
                 DISPLAY 'MORE THAN TWO ROWS'
              END-IF
              IF ROW-TOTAL > IN-LIMIT
                 DISPLAY 'OVER THE LIMIT'
              ELSE
                 DISPLAY 'WITHIN THE LIMIT'
              END-IF
           END-IF
           CLOSE IN-FILE
           STOP RUN.
