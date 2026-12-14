       IDENTIFICATION DIVISION.
       PROGRAM-ID. COBDATFT.
      * Stand-in for CardDemo's assembler date routine: leaves its
      * argument as it is.
       DATA DIVISION.
       LINKAGE SECTION.
       01  LK-REC           PIC X(80).
       PROCEDURE DIVISION USING LK-REC.
       MAIN-PARA.
           GOBACK.
