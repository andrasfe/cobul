       IDENTIFICATION DIVISION.
       PROGRAM-ID. EARLYEND.
      * A first paragraph checks what it reads and ends the program
      * when that is not right, itself or through a routine that gives
      * up; everything else is performed after it.  For the tests of
      * direct.py: what ends the program in a performed paragraph
      * stands in front of all that is performed later.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'INPUT'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS IN-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05 IN-KIND          PIC X(4).
           05 IN-NUM           PIC 9(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  TOTAL               PIC 9(6) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM CHECK-HEAD
           PERFORM WORK-ONE
           PERFORM WORK-TWO
           CLOSE IN-FILE
           STOP RUN.
       CHECK-HEAD.
           OPEN INPUT IN-FILE
           PERFORM NEXT-RECORD
           IF IN-KIND NOT = 'HEAD'
              DISPLAY 'NO HEAD'
              PERFORM GIVE-UP
           END-IF
           IF IN-NUM = 0
              DISPLAY 'AN EMPTY HEAD'
              MOVE 8 TO RETURN-CODE
              STOP RUN
           END-IF.
       WORK-ONE.
           PERFORM NEXT-RECORD
           IF IN-KIND = 'ITEM'
              ADD IN-NUM TO TOTAL
              IF IN-NUM > 500
                 DISPLAY 'A LARGE ITEM'
              END-IF
           ELSE
              DISPLAY 'NOT AN ITEM'
           END-IF.
       WORK-TWO.
           PERFORM NEXT-RECORD
           IF IN-KIND = 'LAST'
              IF IN-NUM = TOTAL
                 DISPLAY 'THE TOTAL IS RIGHT'
              ELSE
                 DISPLAY 'THE TOTAL IS WRONG'
              END-IF
           END-IF.
       NEXT-RECORD.
           READ IN-FILE
              AT END MOVE SPACES TO IN-REC
           END-READ.
       GIVE-UP.
           DISPLAY 'GIVING UP'
           MOVE 16 TO RETURN-CODE
           STOP RUN.
