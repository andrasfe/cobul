       IDENTIFICATION DIVISION.
       PROGRAM-ID. WITLOOP.
      * A loop over CALLs, as IMS programs have it: when the calls
      * change nothing it never ends.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  PCB-STATUS                PIC XX.
       01  SEGMENT-AREA.
           05  SEG-KEY               PIC S9(9) COMP-3.
           05  SEG-KIND              PIC X.
       01  WS-DONE                   PIC X VALUE 'N'.
       01  WS-COUNT                  PIC 9(4) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM NEXT-SEGMENT UNTIL WS-DONE = 'Y'
           IF WS-COUNT = 3
               DISPLAY 'THREE'
           END-IF
           STOP RUN.
       NEXT-SEGMENT.
           MOVE SPACES TO PCB-STATUS
           CALL 'CBLTDLI' USING PCB-STATUS SEGMENT-AREA
           IF PCB-STATUS = 'GB'
               MOVE 'Y' TO WS-DONE
           ELSE
               IF SEG-KEY IS NUMERIC AND SEG-KIND = 'K'
                   ADD 1 TO WS-COUNT
               END-IF
           END-IF.
