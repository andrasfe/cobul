       IDENTIFICATION DIVISION.
       PROGRAM-ID. COPYSET.
      * Items are set by name from the records a routine reads (as in
      * BYNAME).  What the main line tests is not one of them but a
      * copy of one: an override route when the mode says so, else the
      * route made of three items (region, depot, lane), each set by a
      * record of its own.  The first test is on the whole route.  For
      * the tests of direct.py: the records that set an item are looked
      * for where the item is a copy from, and an item is set part by
      * part when no record sets it whole.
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
           05 IN-TEXT          PIC X(6).
       WORKING-STORAGE SECTION.
       01  IN-ST               PIC XX.
       01  IN-END              PIC X VALUE 'N'.
       01  P-ROUTE             VALUE SPACES.
           05 P-REGION         PIC XX.
           05 P-DEPOT          PIC XX.
           05 P-LANE           PIC XX.
       01  P-OVERRIDE          PIC X(6) VALUE SPACES.
       01  P-MODE              PIC X VALUE 'N'.
       01  P-SERVICE           PIC X(6) VALUE SPACES.
       01  USE-ROUTE.
           05 USE-REGION       PIC XX.
           05 USE-DEPOT        PIC XX.
           05 USE-LANE         PIC XX.
       01  USE-SERVICE         PIC X(6).
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           PERFORM READ-PARMS
           IF P-MODE = 'O'
              MOVE P-OVERRIDE TO USE-ROUTE
           ELSE
              MOVE P-ROUTE TO USE-ROUTE
           END-IF
           IF USE-ROUTE = 'NW0417'
              DISPLAY 'THE NORTH-WEST HUB'
           ELSE
              IF USE-REGION = 'SE' AND USE-LANE = '09'
                 DISPLAY 'SOUTH-EAST, LANE NINE'
              END-IF
           END-IF
           IF USE-DEPOT = 'XX'
              DISPLAY 'NO DEPOT'
           END-IF
           MOVE P-SERVICE TO USE-SERVICE
           IF USE-SERVICE = 'EXPRES'
              DISPLAY 'EXPRESS'
           ELSE
              IF USE-SERVICE = 'BULK' AND P-MODE = 'O'
                 DISPLAY 'BULK, OVERRIDDEN'
              END-IF
           END-IF
           CLOSE IN-FILE
           STOP RUN.
       READ-PARMS.
           READ IN-FILE
              AT END MOVE 'Y' TO IN-END
           END-READ
           IF IN-END = 'N' AND IN-KIND = 'PARM'
              EVALUATE IN-NAME
                 WHEN 'REGION'   MOVE IN-TEXT TO P-REGION
                 WHEN 'DEPOT'    MOVE IN-TEXT TO P-DEPOT
                 WHEN 'LANE'     MOVE IN-TEXT TO P-LANE
                 WHEN 'OVERRIDE' MOVE IN-TEXT TO P-OVERRIDE
                 WHEN 'MODE'     MOVE IN-TEXT TO P-MODE
                 WHEN 'SERVICE'  MOVE IN-TEXT TO P-SERVICE
                 WHEN OTHER      CONTINUE
              END-EVALUATE
              GO TO READ-PARMS
           END-IF.
