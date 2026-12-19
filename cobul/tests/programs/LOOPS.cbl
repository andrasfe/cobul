       IDENTIFICATION DIVISION.
       PROGRAM-ID. LOOPS.
      * One loop after another, and a loop inside a loop, each waiting
      * for a routine of its own to say there is no more.  With nothing
      * given for the routines none of them ends.  For the tests of
      * direct.py: a run that is given what ends its first loop and then
      * goes round the next is given what ends that one too, and where
      * the loop it is in was ended before (the inner one, entered again
      * by the outer) the loop around it is ended.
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
           05 IN-MOST          PIC 9(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  SHELF-CODE          PIC S9(4) COMP VALUE 0.
       01  SHELF-QTY           PIC 9(4) VALUE 0.
       01  SHELF-COUNT         PIC 9(6) VALUE 0.
       01  TRUCK-DONE          PIC X VALUE 'N'.
       01  TRUCK-LOAD          PIC 9(4) VALUE 0.
       01  TRUCK-HEAVY         PIC 9(4) VALUE 0.
       01  ORDER-CODE          PIC 9 VALUE 0.
       01  ORDER-KIND          PIC X VALUE SPACE.
       01  ORDER-COUNT         PIC 9(4) VALUE 0.
       01  LINE-CODE           PIC 9 VALUE 0.
       01  LINE-QTY            PIC 9(4) VALUE 0.
       01  LINE-BIG            PIC 9(4) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           READ IN-FILE
              AT END MOVE SPACES TO IN-REC
           END-READ
           IF IN-KIND = 'FULL'
              PERFORM COUNT-SHELVES
              PERFORM LOAD-TRUCKS
              PERFORM TAKE-ORDERS
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       COUNT-SHELVES.
           PERFORM UNTIL SHELF-CODE = 100
              CALL 'NEXTSHLF' USING SHELF-QTY SHELF-CODE
              IF SHELF-CODE = 0
                 ADD 1 TO SHELF-COUNT
              END-IF
           END-PERFORM
           IF SHELF-COUNT > 1
              DISPLAY 'MORE THAN ONE SHELF'
           END-IF.
       LOAD-TRUCKS.
           PERFORM UNTIL TRUCK-DONE = 'Y'
              CALL 'NEXTTRCK' USING TRUCK-LOAD TRUCK-DONE
              IF TRUCK-LOAD > 500
                 ADD 1 TO TRUCK-HEAVY
              END-IF
           END-PERFORM
           IF TRUCK-HEAVY > 0
              DISPLAY 'A HEAVY TRUCK'
           END-IF.
       TAKE-ORDERS.
           PERFORM UNTIL ORDER-CODE = 9
              CALL 'NEXTORDR' USING ORDER-KIND ORDER-CODE
              IF ORDER-CODE NOT = 9
                 ADD 1 TO ORDER-COUNT
                 MOVE 0 TO LINE-CODE
                 PERFORM UNTIL LINE-CODE = 9
                    CALL 'NEXTLINE' USING LINE-QTY LINE-CODE
                    IF LINE-QTY > IN-MOST
                       ADD 1 TO LINE-BIG
                    END-IF
                 END-PERFORM
                 IF ORDER-KIND = 'R'
                    DISPLAY 'A RUSH ORDER'
                 END-IF
              END-IF
           END-PERFORM
           IF ORDER-COUNT > 1
              DISPLAY 'MORE THAN ONE ORDER'
           END-IF
           IF LINE-BIG > 0
              DISPLAY 'A BIG LINE'
           END-IF.
