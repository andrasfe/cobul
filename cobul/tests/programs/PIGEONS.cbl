       IDENTIFICATION DIVISION.
       PROGRAM-ID. PIGEONS.
      * Letters are put into nine pigeon-holes by the number each
      * bears.  The number is not looked at before it is used: a
      * letter with number 0 is put before the first hole, where no
      * hole is, and the sorting goes on.  What is said at the end is
      * said of the holes.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT LETTER-FILE ASSIGN TO 'LETTERS'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS LETTER-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  LETTER-FILE.
       01  LETTER-REC.
           05 LETTER-HOLE      PIC 9.
           05 LETTER-KIND      PIC X.
       WORKING-STORAGE SECTION.
       01  LETTER-ST           PIC XX.
       01  NO-MORE             PIC X VALUE 'N'.
       01  HOLES.
           05 HOLE-KIND        PIC X OCCURS 9 TIMES.
       01  LETTERS-IN          PIC 9(3) VALUE 0.
       01  PARCELS             PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           MOVE SPACES TO HOLES
           OPEN INPUT LETTER-FILE
           PERFORM UNTIL NO-MORE = 'Y'
              READ LETTER-FILE
                 AT END
                    MOVE 'Y' TO NO-MORE
                 NOT AT END
                    PERFORM ONE-LETTER
              END-READ
           END-PERFORM
           IF HOLE-KIND(1) = 'P'
              DISPLAY 'A PARCEL IN THE FIRST HOLE'
           END-IF
           IF PARCELS > 0 AND HOLE-KIND(9) = 'R'
              DISPLAY 'PARCELS, AND A REGISTERED LETTER LAST'
           END-IF
           CLOSE LETTER-FILE
           STOP RUN.
       ONE-LETTER.
           ADD 1 TO LETTERS-IN
           MOVE LETTER-KIND TO HOLE-KIND(LETTER-HOLE)
           IF LETTER-KIND = 'P'
              ADD 1 TO PARCELS
           END-IF
           IF LETTER-HOLE = 0
              DISPLAY 'A LETTER WITH NO HOLE'
           END-IF
           IF HOLE-KIND(LETTER-HOLE) = 'R'
              DISPLAY 'A REGISTERED LETTER WAS PUT IN'
           END-IF.
