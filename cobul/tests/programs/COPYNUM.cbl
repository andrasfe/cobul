       IDENTIFICATION DIVISION.
       PROGRAM-ID. COPYNUM.
      * A number that was never filled in, moved to one of the same
      * description: its bytes are copied, and it is still no number.
      * And a switch that many errands share: it is as the last one of
      * them left it when it is asked for.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-FIRST-TEXT       PIC X(5) VALUE LOW-VALUES.
       01  WS-FIRST REDEFINES WS-FIRST-TEXT PIC S9(3)V99.
       01  WS-SECOND-TEXT      PIC X(5) VALUE SPACES.
       01  WS-SECOND REDEFINES WS-SECOND-TEXT PIC S9(3)V99.
       01  WS-LETTER           PIC X VALUE SPACE.
       01  WS-SWITCH           PIC X VALUE 'N'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           MOVE WS-FIRST TO WS-SECOND.
           IF WS-SECOND-TEXT = LOW-VALUES
              DISPLAY 'NEVER FILLED IN'
           ELSE
              DISPLAY 'A NUMBER'
           END-IF.
           ACCEPT WS-LETTER.
           IF WS-LETTER = 'A'
              MOVE 'Y' TO WS-SWITCH
           END-IF.
           ACCEPT WS-LETTER.
           IF WS-LETTER NOT = 'B'
              MOVE 'N' TO WS-SWITCH
           END-IF.
           IF WS-SWITCH = 'Y'
              DISPLAY 'STILL ON'
           END-IF.
           STOP RUN.
