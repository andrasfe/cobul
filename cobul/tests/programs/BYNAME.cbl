       IDENTIFICATION DIVISION.
       PROGRAM-ID. BYNAME.
      * A routine sets items by name from the records it reads: first
      * a run of "PARM" records, then, after every "WORK" record, any
      * "SET " records that follow it.  The tests of the main line are
      * on those items only, which nothing else sets.  For the tests
      * of direct.py: an item is set under a decision (WHEN its name)
      * that a run never comes to unless a record with that name is
      * put into what it reads, before the record that is there.
      * One item (P-DEBUG) is not given what the record has but a
      * fixed value, when the record says ON.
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
           05 IN-NAME          PIC X(8).
           05 IN-TEXT          PIC X(4).
           05 IN-NUM           PIC 9(4).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  IN-END              PIC X VALUE 'N'.
       01  HELD                PIC X VALUE 'N'.
       01  HELD-REC            PIC X(20).
       01  P-MODE              PIC X(4) VALUE SPACES.
       01  P-LIMIT             PIC 9(4) VALUE 0.
       01  P-REGION            PIC X(4) VALUE SPACES.
       01  P-COUNT             PIC 9(4) VALUE 0.
       01  P-DEBUG             PIC X VALUE 'N'.
       01  W-CODE              PIC X(4) VALUE SPACES.
       01  W-AMOUNT            PIC 9(4) VALUE 0.
       01  W-FLAG              PIC X(4) VALUE SPACES.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM READ-PARMS
           IF P-MODE = 'FAST'
              DISPLAY 'FAST MODE'
              IF P-LIMIT > 250
                 DISPLAY 'A HIGH LIMIT'
              END-IF
           ELSE
              IF P-REGION = 'EAST' AND P-COUNT = 3
                 DISPLAY 'EAST, THREE'
              END-IF
           END-IF
           IF P-DEBUG = 'Y'
              DISPLAY 'DEBUG IS ON'
           END-IF
           PERFORM ONE-WORK
           IF W-CODE = 'STOP'
              DISPLAY 'STOP CODE'
           ELSE
              IF W-AMOUNT > P-LIMIT
                 DISPLAY 'OVER THE LIMIT'
              END-IF
              IF W-FLAG = 'HOLD'
                 DISPLAY 'ON HOLD'
              END-IF
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       READ-PARMS.
           PERFORM NEXT-RECORD
           IF IN-KIND = 'PARM'
              EVALUATE IN-NAME
                 WHEN 'MODE'    MOVE IN-TEXT TO P-MODE
                 WHEN 'LIMIT'   MOVE IN-NUM  TO P-LIMIT
                 WHEN 'REGION'  MOVE IN-TEXT TO P-REGION
                 WHEN 'COUNT'   MOVE IN-NUM  TO P-COUNT
                 WHEN 'DEBUG'
                    IF IN-TEXT = 'ON  '
                       MOVE 'Y' TO P-DEBUG
                    END-IF
                 WHEN OTHER     CONTINUE
              END-EVALUATE
              GO TO READ-PARMS
           END-IF
           MOVE IN-REC TO HELD-REC
           MOVE 'Y' TO HELD.
       ONE-WORK.
           PERFORM NEXT-RECORD
           PERFORM SET-ITEMS.
       SET-ITEMS.
           PERFORM NEXT-RECORD
           IF IN-END = 'N'
              IF IN-KIND = 'SET '
                 EVALUATE IN-NAME
                    WHEN 'CODE'    MOVE IN-TEXT TO W-CODE
                    WHEN 'AMOUNT'  MOVE IN-NUM  TO W-AMOUNT
                    WHEN 'FLAG'    MOVE IN-TEXT TO W-FLAG
                    WHEN OTHER     CONTINUE
                 END-EVALUATE
                 GO TO SET-ITEMS
              ELSE
                 MOVE IN-REC TO HELD-REC
                 MOVE 'Y' TO HELD
              END-IF
           END-IF.
       NEXT-RECORD.
           IF HELD = 'Y'
              MOVE HELD-REC TO IN-REC
              MOVE 'N' TO HELD
           ELSE
              READ IN-FILE
                 AT END MOVE 'Y' TO IN-END
                        MOVE SPACES TO IN-REC
              END-READ
           END-IF.
