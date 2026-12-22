       IDENTIFICATION DIVISION.
       PROGRAM-ID. BRIDGE.
      * A weighbridge.  Fifty lorries are weighed in a day; for each
      * the bridge asks for one ticket (GET-TICKET), which reads one
      * record of the ticket file and gives back what it says: the
      * kind of load, the weight, the axles and where the lorry is
      * from.  Nothing is kept from one ticket to the next.  When the
      * tickets are at their end the file is not read again and
      * every ticket is an empty one.  What is done with a ticket is
      * in ONE-LORRY and in what it performs; GET-TICKET and
      * CHECK-TICKET are the bridge's routine.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT TICKET-FILE ASSIGN TO 'TICKETS'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS TICKET-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  TICKET-FILE.
       01  TICKET-REC.
           05 TK-KIND          PIC X.
           05 TK-WEIGHT        PIC 9(5).
           05 TK-AXLES         PIC 9.
           05 TK-FROM          PIC X(3).
           05 TK-PLATE         PIC X(8).
           05 FILLER           PIC X(22).
       WORKING-STORAGE SECTION.
       01  TICKET-ST           PIC XX.
       01  NO-MORE             PIC X VALUE 'N'.
       01  T-KIND              PIC X VALUE SPACE.
       01  T-WEIGHT            PIC 9(5) VALUE 0.
       01  T-AXLES             PIC 9 VALUE 0.
       01  T-FROM              PIC X(3) VALUE SPACES.
       01  T-GOOD              PIC X VALUE 'N'.
       01  LORRY               PIC 9(3) VALUE 0.
       01  PER-AXLE            PIC 9(5) VALUE 0.
       01  DAY-WEIGHT          PIC 9(7) VALUE 0.
       01  HEAVY-RUN           PIC 9(3) VALUE 0.
       01  GRAVEL-LOADS        PIC 9(3) VALUE 0.
       01  TIMBER-LOADS        PIC 9(3) VALUE 0.
       01  ABROAD              PIC 9(3) VALUE 0.
       01  TURNED-BACK         PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT TICKET-FILE
           PERFORM ONE-LORRY VARYING LORRY FROM 1 BY 1
                   UNTIL LORRY > 50
           IF DAY-WEIGHT > 400000
              DISPLAY 'A HEAVY DAY'
           END-IF
           IF GRAVEL-LOADS > 2 AND TIMBER-LOADS > 0
              DISPLAY 'GRAVEL AND TIMBER'
           END-IF
           IF TURNED-BACK > 1
              DISPLAY 'MORE THAN ONE TURNED BACK'
           END-IF
           CLOSE TICKET-FILE
           STOP RUN.
       ONE-LORRY.
           PERFORM GET-TICKET
           IF T-GOOD = 'Y'
              ADD T-WEIGHT TO DAY-WEIGHT
              PERFORM BY-KIND
              PERFORM BY-WEIGHT
           END-IF
           IF LORRY = 17
              IF T-FROM = 'NOR'
                 DISPLAY 'THE SEVENTEENTH IS FROM THE NORTH'
              ELSE
                 DISPLAY 'THE SEVENTEENTH IS FROM ELSEWHERE'
              END-IF
           END-IF
           IF LORRY = 33
              IF T-KIND = 'L' AND T-WEIGHT < 900
                 DISPLAY 'A LIGHT LOAD OF LIVESTOCK LATE IN THE DAY'
              END-IF
           END-IF
           IF LORRY = 46
              IF T-AXLES > 5
                 DISPLAY 'A LONG ONE NEAR THE END'
              END-IF
           END-IF.
       BY-KIND.
           EVALUATE T-KIND
              WHEN 'G'
                 ADD 1 TO GRAVEL-LOADS
              WHEN 'T'
                 ADD 1 TO TIMBER-LOADS
                 IF T-AXLES < 3
                    DISPLAY 'TIMBER ON A SHORT LORRY'
                 END-IF
              WHEN 'L'
                 IF T-FROM NOT = 'LOC'
                    ADD 1 TO ABROAD
                    IF ABROAD > 2
                       DISPLAY 'MUCH LIVESTOCK FROM AWAY'
                    END-IF
                 END-IF
              WHEN OTHER
                 CONTINUE
           END-EVALUATE.
       BY-WEIGHT.
           DIVIDE T-WEIGHT BY T-AXLES GIVING PER-AXLE
           IF PER-AXLE > 9000
              ADD 1 TO HEAVY-RUN
              IF HEAVY-RUN > 2
                 ADD 1 TO TURNED-BACK
                 DISPLAY 'THE THIRD HEAVY ONE IN A ROW IS TURNED BACK'
                 MOVE 0 TO HEAVY-RUN
              END-IF
           ELSE
              MOVE 0 TO HEAVY-RUN
           END-IF
           IF T-WEIGHT > 44000
              DISPLAY 'OVER THE LIMIT OF THE ROAD'
           END-IF.
       GET-TICKET.
           MOVE SPACE TO T-KIND
           MOVE 0 TO T-WEIGHT
           MOVE 0 TO T-AXLES
           MOVE SPACES TO T-FROM
           MOVE 'N' TO T-GOOD
           IF NO-MORE = 'Y'
              EXIT PARAGRAPH
           END-IF
           READ TICKET-FILE
              AT END
                 MOVE 'Y' TO NO-MORE
              NOT AT END
                 PERFORM CHECK-TICKET
           END-READ.
       CHECK-TICKET.
           IF TICKET-ST NOT = '00'
              EXIT PARAGRAPH
           END-IF
           IF TK-WEIGHT NOT NUMERIC OR TK-AXLES NOT NUMERIC
              EXIT PARAGRAPH
           END-IF
           IF TK-AXLES < 2
              EXIT PARAGRAPH
           END-IF
           MOVE TK-KIND TO T-KIND
           MOVE TK-WEIGHT TO T-WEIGHT
           MOVE TK-AXLES TO T-AXLES
           MOVE TK-FROM TO T-FROM
           MOVE 'Y' TO T-GOOD.
