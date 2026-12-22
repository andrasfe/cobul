       IDENTIFICATION DIVISION.
       PROGRAM-ID. BAKERY.
      * A day of fifty batches.  For each batch the baker looks through
      * the day's slips twice: for the flour slip that bears the
      * batch's number, and then for the reading of the oven the batch
      * goes into.  The two are told apart in different ways, and a
      * slip that is not the one looked for is passed over (that the
      * oven's reading was found is said by a paragraph of its own).
      * When the slips are at their end the batch is baked as usual,
      * and so is every batch after it.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT SLIP-FILE ASSIGN TO 'SLIPS'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS SLIP-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  SLIP-FILE.
       01  FLOUR-SLIP.
           05 FL-KIND          PIC X.
           05 FL-BATCH         PIC 9(3).
           05 FL-GRAIN         PIC X.
           05 FL-KILOS         PIC 9(3).
           05 FILLER           PIC X(4).
       01  OVEN-SLIP.
           05 OV-TAG           PIC X(4).
           05 OV-LETTER        PIC X.
           05 OV-HEAT          PIC 9(3).
           05 OV-DOOR          PIC X.
           05 FILLER           PIC X(3).
       WORKING-STORAGE SECTION.
       01  SLIP-ST             PIC XX.
       01  NO-MORE             PIC X VALUE 'N'.
       01  FOUND-IT            PIC X VALUE 'N'.
       01  BATCH               PIC 9(3) VALUE 0.
       01  THIRD               PIC 9(3) VALUE 0.
       01  OVEN-NO             PIC 9 VALUE 0.
       01  OVEN-LETTER         PIC X VALUE 'A'.
       01  GRAIN               PIC X VALUE 'W'.
       01  KILOS               PIC 9(3) VALUE 0.
       01  HEAT                PIC 9(3) VALUE 0.
       01  DOOR                PIC X VALUE 'S'.
       01  RYE-BATCHES         PIC 9(3) VALUE 0.
       01  HOT-BATCHES         PIC 9(3) VALUE 0.
       01  OVENS-READ          PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT SLIP-FILE
           PERFORM ONE-BATCH VARYING BATCH FROM 1 BY 1 UNTIL BATCH > 50
           IF RYE-BATCHES > 0 AND HOT-BATCHES > 0
              DISPLAY 'RYE, AND A HOT OVEN'
           END-IF
           CLOSE SLIP-FILE
           STOP RUN.
       ONE-BATCH.
           DIVIDE BATCH BY 3 GIVING THIRD REMAINDER OVEN-NO
           EVALUATE OVEN-NO
              WHEN 0
                 MOVE 'A' TO OVEN-LETTER
              WHEN 1
                 MOVE 'B' TO OVEN-LETTER
              WHEN OTHER
                 MOVE 'C' TO OVEN-LETTER
           END-EVALUATE
           PERFORM FIND-FLOUR
           PERFORM FIND-OVEN
           IF GRAIN = 'R'
              ADD 1 TO RYE-BATCHES
           END-IF
           IF HEAT > 220
              ADD 1 TO HOT-BATCHES
           END-IF
           IF BATCH = 19
              IF GRAIN = 'S'
                 DISPLAY 'SPELT FOR THE LONG LOAVES'
              ELSE
                 DISPLAY 'THE LONG LOAVES AS USUAL'
              END-IF
           END-IF
           IF BATCH = 33
              IF KILOS > 40
                 DISPLAY 'A DOUBLE BATCH OF ROLLS'
              END-IF
              IF DOOR = 'O'
                 DISPLAY 'THE ROLLS WENT IN WITH THE DOOR OPEN'
              END-IF
           END-IF
           IF BATCH = 47
              EVALUATE TRUE
                 WHEN HEAT > 260
                    DISPLAY 'THE LAST TRAYS BURNT'
                 WHEN HEAT > 0 AND HEAT < 150
                    DISPLAY 'THE LAST TRAYS ARE PALE'
                 WHEN OTHER
                    CONTINUE
              END-EVALUATE
           END-IF.
       FIND-FLOUR.
           MOVE 'W' TO GRAIN
           MOVE 0 TO KILOS
           MOVE 'N' TO FOUND-IT
           PERFORM UNTIL NO-MORE = 'Y' OR FOUND-IT = 'Y'
              READ SLIP-FILE
                 AT END
                    MOVE 'Y' TO NO-MORE
                 NOT AT END
                    IF FL-KIND = 'F' AND FL-BATCH IS NUMERIC
                       IF FL-BATCH = BATCH
                          MOVE 'Y' TO FOUND-IT
                          MOVE FL-GRAIN TO GRAIN
                          IF FL-KILOS IS NUMERIC
                             MOVE FL-KILOS TO KILOS
                          END-IF
                       END-IF
                    END-IF
              END-READ
           END-PERFORM.
       FIND-OVEN.
           MOVE 0 TO HEAT
           MOVE 'S' TO DOOR
           MOVE 'N' TO FOUND-IT
           PERFORM UNTIL NO-MORE = 'Y' OR FOUND-IT = 'Y'
              READ SLIP-FILE
                 AT END
                    MOVE 'Y' TO NO-MORE
                 NOT AT END
                    IF OV-TAG = 'OVEN' AND OV-LETTER = OVEN-LETTER
                       PERFORM OVEN-FOUND
                       MOVE OV-DOOR TO DOOR
                       IF OV-HEAT IS NUMERIC
                          MOVE OV-HEAT TO HEAT
                       END-IF
                    END-IF
              END-READ
           END-PERFORM.
       OVEN-FOUND.
           ADD 1 TO OVENS-READ
           DISPLAY 'READING OF OVEN ' OVEN-LETTER
           MOVE 'Y' TO FOUND-IT.
