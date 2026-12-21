       IDENTIFICATION DIVISION.
       PROGRAM-ID. CONVOY.
      * A convoy passes a gate: a lead car, then twelve wagons that
      * bear their place in the line, then a tail car that says how
      * many wagons went before it.  What is said of the convoy as a
      * whole is said only when all of it came through in order: no
      * record by itself gets there, only fourteen of them, each the
      * one the place in the line asks for.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT GATE-FILE ASSIGN TO 'GATE'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS GATE-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  GATE-FILE.
       01  GATE-REC.
           05 CAR-KIND         PIC X.
           05 CAR-PLACE        PIC 9(3).
           05 CAR-LOAD         PIC 9(4).
       WORKING-STORAGE SECTION.
       01  GATE-ST             PIC XX.
       01  NO-MORE             PIC X VALUE 'N'.
       01  NEXT-PLACE          PIC 9(3) VALUE 0.
       01  ALL-LOAD            PIC 9(6) VALUE 0.
       01  EMPTY-ONES          PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT GATE-FILE
           PERFORM NEXT-CAR
           IF NO-MORE = 'Y' OR CAR-KIND NOT = 'L'
              DISPLAY 'NO LEAD CAR'
              PERFORM THE-END
           END-IF
           PERFORM ONE-WAGON 12 TIMES
           PERFORM NEXT-CAR
           IF NO-MORE = 'Y' OR CAR-KIND NOT = 'T'
              DISPLAY 'NO TAIL CAR'
              PERFORM THE-END
           END-IF
           IF CAR-PLACE NOT = 12
              DISPLAY 'THE TAIL CAR COUNTS WRONG'
           ELSE
              DISPLAY 'THE TAIL CAR COUNTS RIGHT'
           END-IF
           IF ALL-LOAD > 20000
              DISPLAY 'A HEAVY CONVOY'
           ELSE
              DISPLAY 'A LIGHT CONVOY'
           END-IF
           IF EMPTY-ONES > 0
              DISPLAY 'WITH EMPTY WAGONS'
           END-IF
           PERFORM THE-END.
       ONE-WAGON.
           PERFORM NEXT-CAR
           ADD 1 TO NEXT-PLACE
           IF NO-MORE = 'Y' OR CAR-KIND NOT = 'W'
              DISPLAY 'NOT A WAGON'
              PERFORM THE-END
           END-IF
           IF CAR-PLACE NOT = NEXT-PLACE
              DISPLAY 'OUT OF ITS PLACE'
              PERFORM THE-END
           END-IF
           IF CAR-LOAD = 0
              ADD 1 TO EMPTY-ONES
           END-IF
           ADD CAR-LOAD TO ALL-LOAD.
       NEXT-CAR.
           IF NO-MORE = 'N'
              READ GATE-FILE
                 AT END
                    MOVE 'Y' TO NO-MORE
              END-READ
           END-IF.
       THE-END.
           CLOSE GATE-FILE
           STOP RUN.
