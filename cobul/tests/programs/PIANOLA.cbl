       IDENTIFICATION DIVISION.
       PROGRAM-ID. PIANOLA.
      * A roll for a player piano: eight bars, each a record 'B' with
      * its number, and before any bar there may be stops ('S'): a
      * record that sets the tempo, the loudness or the pedal for what
      * follows.  A record that is no stop is the next bar's, and is
      * held until that bar is played.  What the stops did is looked at
      * when the eighth bar has been played, and only then.  A roll
      * with a bar missing is given back.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ROLL-FILE ASSIGN TO 'ROLL'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS ROLL-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  ROLL-FILE.
       01  ROLL-REC.
           05 ROLL-KIND        PIC X.
           05 ROLL-WHAT        PIC X.
           05 ROLL-VALUE       PIC 9(3).
       WORKING-STORAGE SECTION.
       01  ROLL-ST             PIC XX.
       01  ROLL-END            PIC X VALUE 'N'.
       01  HELD-FLAG           PIC X VALUE 'N'.
       01  HELD-REC            PIC X(5).
       01  THIS-REC.
           05 THIS-KIND        PIC X.
           05 THIS-WHAT        PIC X.
           05 THIS-VALUE       PIC 9(3).
       01  BAR-NO              PIC 9(3) VALUE 0.
       01  TEMPO               PIC 9(3) VALUE 90.
       01  LOUDNESS            PIC 9(3) VALUE 50.
       01  PEDAL               PIC X VALUE 'U'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT ROLL-FILE
           PERFORM ONE-BAR 8 TIMES
           IF TEMPO > 160
              DISPLAY 'PRESTO'
           ELSE
              DISPLAY 'NOT SO FAST'
           END-IF
           IF LOUDNESS = 0
              DISPLAY 'A SILENT ROLL'
           END-IF
           IF PEDAL = 'D'
              DISPLAY 'THE PEDAL IS LEFT DOWN'
           END-IF
           PERFORM THE-END.
       ONE-BAR.
           ADD 1 TO BAR-NO
           PERFORM STOPS
           PERFORM NEXT-REC
           IF ROLL-END = 'Y' OR THIS-KIND NOT = 'B'
              DISPLAY 'A BAR IS MISSING'
              PERFORM THE-END
           END-IF
           IF THIS-VALUE NOT = BAR-NO
              DISPLAY 'THE BARS ARE NOT IN ORDER'
              PERFORM THE-END
           END-IF.
       STOPS.
           PERFORM NEXT-REC
           IF ROLL-END = 'N'
              IF THIS-KIND = 'S'
                 EVALUATE THIS-WHAT
                    WHEN 'T'
                       MOVE THIS-VALUE TO TEMPO
                    WHEN 'L'
                       MOVE THIS-VALUE TO LOUDNESS
                    WHEN 'P'
                       MOVE 'D' TO PEDAL
                    WHEN OTHER
                       CONTINUE
                 END-EVALUATE
                 GO TO STOPS
              ELSE
                 MOVE THIS-REC TO HELD-REC
                 MOVE 'Y' TO HELD-FLAG
              END-IF
           END-IF.
       NEXT-REC.
           IF HELD-FLAG = 'Y'
              MOVE HELD-REC TO THIS-REC
              MOVE 'N' TO HELD-FLAG
           ELSE
              IF ROLL-END = 'N'
                 READ ROLL-FILE INTO THIS-REC
                    AT END
                       MOVE 'Y' TO ROLL-END
                 END-READ
              END-IF
           END-IF.
       THE-END.
           CLOSE ROLL-FILE
           STOP RUN.
