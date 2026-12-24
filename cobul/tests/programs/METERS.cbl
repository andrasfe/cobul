       IDENTIFICATION DIVISION.
       PROGRAM-ID. METERS.
      *> Readings with the character of their unit: some of these are
      *> digits to one who reads them (a small 2 for square metres) and
      *> no numbers.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT READINGS ASSIGN TO "READINGS"
               ORGANIZATION IS SEQUENTIAL
               FILE STATUS IS READ-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  READINGS.
       01  READING.
           05  R-UNIT              PIC X(01).
           05  R-SIZE              PIC 9(03).
       WORKING-STORAGE SECTION.
       01  READ-ST                 PIC X(02).
       01  TOTALS.
           05  N-AREA              PIC 9(05) VALUE 0.
           05  N-SPACE             PIC 9(05) VALUE 0.
           05  N-PLAIN             PIC 9(05) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT READINGS.
           IF READ-ST NOT = "00"
               DISPLAY "NO READINGS"
               STOP RUN
           END-IF.
           PERFORM UNTIL READ-ST = "10"
               READ READINGS
                   AT END MOVE "10" TO READ-ST
                   NOT AT END PERFORM ADD-IT
               END-READ
           END-PERFORM.
           CLOSE READINGS.
           IF N-AREA > 20
               DISPLAY "LARGE"
           END-IF.
           STOP RUN.
       ADD-IT.
           EVALUATE R-UNIT
               WHEN X"B2"
                   ADD R-SIZE TO N-AREA
               WHEN X"B3"
                   ADD R-SIZE TO N-SPACE
               WHEN OTHER
                   ADD 1 TO N-PLAIN
           END-EVALUATE.
