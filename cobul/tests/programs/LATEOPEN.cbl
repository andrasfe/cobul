      * Two loops that go round twenty times whatever they are given;
      * how often they go round after that is for WS-IN to say.  The
      * first is a PERFORM UNTIL, the second goes back with GO TO.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. LATEOPEN.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 WS-IN.
          05 WS-CH             PIC X OCCURS 4.
       01 WS-ROUND             PIC 99 VALUE 0.
       01 WS-PLACE             PIC 99 VALUE 0.
       01 WS-DONE              PIC X  VALUE "N".
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM ONE-ROUND UNTIL WS-DONE = "Y".
           IF WS-ROUND = 23
              DISPLAY "THE THIRD ENDS IT".
           IF WS-ROUND = 26
              DISPLAY "NEVER".
           MOVE 0 TO WS-ROUND.
           MOVE "N" TO WS-DONE.
       GO-ROUND.
           PERFORM ONE-ROUND.
           IF WS-DONE NOT = "Y"
              GO TO GO-ROUND.
           IF WS-ROUND = 24
              DISPLAY "THE FOURTH ENDS IT".
           IF WS-ROUND = 26
              DISPLAY "NEVER".
           GOBACK.
       ONE-ROUND.
           ADD 1 TO WS-ROUND.
           IF WS-ROUND > 20
              SUBTRACT 20 FROM WS-ROUND GIVING WS-PLACE
              IF WS-PLACE > 4
                 MOVE "Y" TO WS-DONE
              ELSE
                 IF WS-CH (WS-PLACE) = "."
                    MOVE "Y" TO WS-DONE.
