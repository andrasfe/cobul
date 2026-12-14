       IDENTIFICATION DIVISION.
       PROGRAM-ID. ENDS.
      * The ways a program can end, chosen by WS-MODE (an entry value):
      * 0 runs off the end, 1 GOBACK, 2 the called program does STOP RUN,
      * 3 abend (CALL of a missing program), 4 the called program does
      * EXIT PROGRAM.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-MODE          PIC 9 VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           IF WS-MODE = 1
               MOVE 3 TO RETURN-CODE
               GOBACK
           END-IF
           IF WS-MODE = 2 OR 4
               CALL 'ENDSUB' USING WS-MODE
               DISPLAY 'BACK FROM ENDSUB'
           END-IF
           IF WS-MODE = 3
               PERFORM ABEND-PARA
           END-IF
           GO TO LAST-PARA.
       ABEND-PARA.
           CALL 'NOSUCHPROGRAM'.
       LAST-PARA.
           DISPLAY 'LAST'.
       END PROGRAM ENDS.

       IDENTIFICATION DIVISION.
       PROGRAM-ID. ENDSUB.
       DATA DIVISION.
       LINKAGE SECTION.
       01  LK-MODE          PIC 9.
       PROCEDURE DIVISION USING LK-MODE.
       SUB-PARA.
           IF LK-MODE = 2
               MOVE 5 TO RETURN-CODE
               STOP RUN
           END-IF
           EXIT PROGRAM.
       END PROGRAM ENDSUB.
