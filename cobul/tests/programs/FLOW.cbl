       IDENTIFICATION DIVISION.
       PROGRAM-ID. FLOW.
      * Sections, GO TO DEPENDING, GO TO out of a PERFORM range,
      * nested PERFORMs and statements outside any paragraph.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-N             PIC 9 VALUE 2.
       01  WS-STEPS         PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
       MAIN SECTION.
           ADD 1 TO WS-STEPS.
       MAIN-START.
           PERFORM WORK
           PERFORM RANGE-A THRU RANGE-C
           GO TO ONE TWO THREE DEPENDING ON WS-N.
       MAIN-NEVER.
           DISPLAY 'NOT REACHED'.
       WORK SECTION.
       WORK-FIRST.
           ADD 1 TO WS-STEPS
           PERFORM WORK-INNER.
       WORK-SECOND.
           ADD 1 TO WS-STEPS.
       WORK-INNER.
           ADD 10 TO WS-STEPS.
       RANGE SECTION.
       RANGE-A.
           IF WS-N = 2
               GO TO RANGE-C
           END-IF.
       RANGE-B.
           DISPLAY 'SKIPPED'.
       RANGE-C.
           EXIT.
       TARGETS SECTION.
       ONE.
           DISPLAY 'ONE'.
       TWO.
           DISPLAY 'TWO STEPS=' WS-STEPS
           STOP RUN.
       THREE.
           DISPLAY 'THREE'.
