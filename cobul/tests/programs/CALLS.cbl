       IDENTIFICATION DIVISION.
       PROGRAM-ID. CALLS.
      * CALL of a cobul-compiled program, of a system routine, and of a
      * program that does not exist.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-TEXT          PIC X(5) VALUE 'hello'.
       01  WS-LEN           PIC 9(4) COMP VALUE 5.
       01  WS-AMOUNT        PIC S9(5)V99 COMP-3 VALUE 12.50.
       01  WS-RESULT        PIC 9(3) VALUE 0.
       01  WS-MISSING       PIC X(8) VALUE 'NOSUCHPG'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           CALL 'CALLEE' USING WS-AMOUNT WS-RESULT
           DISPLAY 'RESULT=' WS-RESULT ' RC=' RETURN-CODE
           CALL 'C$TOUPPER' USING WS-TEXT BY VALUE 5
           DISPLAY 'TEXT=' WS-TEXT
           CALL WS-MISSING USING WS-TEXT
               ON EXCEPTION
                   DISPLAY 'NO SUCH PROGRAM'
           END-CALL
           CALL 'CALLEE' USING WS-AMOUNT WS-RESULT
           DISPLAY 'RESULT=' WS-RESULT
           STOP RUN.
       END PROGRAM CALLS.

       IDENTIFICATION DIVISION.
       PROGRAM-ID. CALLEE.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-CALLS         PIC 9(2) VALUE 0.
       LINKAGE SECTION.
       01  LK-AMOUNT        PIC S9(5)V99 COMP-3.
       01  LK-RESULT        PIC 9(3).
       01  LK-UNUSED        PIC X(4).
       PROCEDURE DIVISION USING LK-AMOUNT LK-RESULT.
       CALLEE-MAIN.
           ADD 1 TO WS-CALLS
           PERFORM CALLEE-WORK
           MOVE 4 TO RETURN-CODE
           GOBACK.
       CALLEE-WORK.
           COMPUTE LK-RESULT = LK-AMOUNT * 2 + WS-CALLS.
       END PROGRAM CALLEE.
